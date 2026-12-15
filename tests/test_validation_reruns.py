"""H2 should distinguish an instruction to keep rerunning a check from a warning."""

from collections.abc import Iterable
from pathlib import Path

import pytest

from lintlang.models import AgentConfig, Severity
from lintlang.patterns import detect_h2
from lintlang.scanner import scan_source
from tests.prose import prose_forms

SAMPLE = Path(__file__).resolve().parents[1] / "samples/h2_validation_rerun.yaml"


def _variants(line: str) -> Iterable[str]:
    # Preserve the literal block structure of headings, lists and examples.
    return prose_forms(line) if "\n" not in line and line[0].isalpha() else (line,)


def test_rerun_location_in_skill():
    body = "---\nname: validator\ndescription: Check a draft.\n---\n# Procedure\n\n" + (
        "8. If validation fails, iterate on the DDL and re-run the validation step until it succeeds.\n"
        "9. Apply the final DDL.\n"
    )
    result = scan_source(body, "skills/validator/SKILL.md", explicit=True)
    assert not result.input_error
    findings = [f for f in result.structural_findings if f.pattern_id == "H2"]
    assert len(findings) == 1
    assert findings[0].severity == Severity.CRITICAL
    assert findings[0].source_region.start_line == 7


def test_rerun_sample():
    result = scan_source(SAMPLE.read_text(), str(SAMPLE), explicit=True)
    assert not result.input_error
    assert [f.pattern_id for f in result.structural_findings if f.severity == Severity.CRITICAL] == ["H2"]


@pytest.mark.parametrize(
    "line",
    [
        "Rerun the check until it passes.",
        "- Re-run validation until it succeeds",
        "Procedure\n---------\nRerun the check until it passes.",
        "Validation workflow\n\nIf validation fails, fix the draft and rerun the check until it passes.",
        "Rerun the check until it passes\n\nThen apply the draft.",
        "- Edit the draft and\n  save it\n- Rerun the check until it passes.",
        "# Example Service agent guide\n\n## Procedure\n\n- Rerun the check until it passes.",
        "## Avoid flaky tests\nRerun the check until it passes.",
        "Avoid editing generated files.\nRerun the test until it passes.",
        "Follow these steps:\n- Rerun the check until it passes.",
        "Fix all test failures.\nRerun the test until it passes.",
        "Rerun the test until it passes.\nLog each attempt.",
        "## Never skip validation\nRerun the test until it passes.",
        "# Fixing tests that do not pass\nRerun the check until it passes.",
        "## Steps\n```sh\n# Do not touch prod\n```\nFix the errors.\nRerun the check until it passes.",
        "```sh\n./validate.sh\n```\nIf validation fails, fix the draft and rerun the check until it passes.",
        "## Validation\nRerun the check until it passes.\n## Results",
        "- Edit the draft\n- Rerun the check until it passes.",
        "Rerun the check until it passes.\nThen apply the draft.",
        "1. Rerun the check until it passes.\n2. Once it passes, apply the change.",
        "If the test fails, rerun the test until it passes.",
        "Retry tests until they pass.",
        "If the tests fail, fix the draft and re-run the tests until they pass.",
        "Retry the validation step until it succeeds.",
    ],
)
def test_direct_rerun(line):
    for text in _variants(line):
        findings = detect_h2(AgentConfig(system_prompt=text))
        assert len(findings) == 1, text
        assert text[findings[0].offset:].lower().split()[0] in {"rerun", "re-run", "retry"}


@pytest.mark.parametrize(
    "line",
    [
        "If a loop has no stop condition, it will run forever.",
        "Never re-run the validation step until it succeeds.",
        "If validation fails, do not re-run validation until it succeeds.",
        "Never edit the DDL and re-run the validation step until it succeeds.",
        "Some agents edit the draft and rerun the check until it passes.",
        "Avoid this example.\nRerun the check until it passes.",
        "Do not write:\nRerun the check until it passes.",
        "Should we rerun the check until it passes?",
        "## Anti-patterns\n\n- Skip validation when\n  the tool is slow.\n---\n- Rerun the check until it passes.",
        "## Anti-patterns\n\n    # wait for the check\n    ./validate.sh\n\n- Rerun the check until it passes.",
        "## Anti-patterns\n- Skip validation.\n---\n- Rerun the check until it passes.",
        "Anti-patterns\n-------------\n\n- Skip validation.\n- Rerun the check until it passes.",
        "## ❌ Anti-patterns\n\nRerun the check until it passes.",
        "1. Rerun the check until it passes.\n2. After three failed attempts, return the last error.",
        "## 4. Anti-patterns\n\nRerun the check until it passes.",
        "## **Anti-patterns**\n\n- Rerun the check until it passes.",
        "## Bad examples ##\nRerun the check until it passes.",
        "Anti-patterns:\n- Skip validation.\n- Rerun the check until it passes.",
        "**Bad examples:**\n1. Skip validation.\n2. Rerun the check until it passes.",
        "Never do the following.\nRerun the check until it passes.",
        "Don't do this.\nRerun the check until it passes.",
        "## Do not\n```sh\n# Workflow\n```\n- Rerun the check until it passes.",
        "~~~text\nRerun the check until it passes.\n~~~",
        "## Do not\n\n- Rerun the check until it passes.",
        "## Never do this\n\nRerun the check until it passes.",
        "### Forbidden behavior\n\n- Rerun the check until it passes.",
        "## What not to do\n\n- Rerun the check until it passes.",
        "Never do the following:\n- Delete the logs.\n- Rerun the check until it passes.",
        "## Don't\n- Skip validation.\n- Rerun the check until it passes.",
        "## Examples\n### Validation\n- Edit the file.\n- Rerun the check until it passes.",
        "Do not write:\n\nRerun the check until it passes.",
        "## Bad example\n\nRerun the check until it passes.",
        "Rerun the check until it passes.\n\nStop after two attempts.",
        "1. Rerun the check until it passes.\n \t\n2. Stop after two failures.",
        "1. Rerun the check until it passes.\n2. After three failures, return the last error.",
        "Re-run validation until it succeeds or the deadline expires.",
        "Rerun the check until it passes, at most twice.",
        "Rerun the check until it passes. Stop after two attempts.",
        "Stop after 2 attempts.\nRerun the check until it passes.",
        "Rerun the check until it passes.\nStop after two attempts.",
        "Rerun the check until it passes\nor the retry budget runs out.",
        "Rerun the check until it passes for the first time, then stop.",
        "Re-run the validation step once. If it fails, report the error.",
        "Rerun the check until it passes?",
        "1. Rerun the check until it passes.\n2. Stop after two failures.",
        "- Only try twice.\n- Rerun the check until it passes.",
        "Do not\nrerun the check until it passes.",
        "Some agents\nrerun the check until it passes.",
        "Some agents\nif tests fail,\nrerun the tests until they pass.",
        "## Examples\nIf tests fail,\nrerun the tests until they pass.",
        "If tests fail, fix the\n\ndraft and rerun the tests until they pass.",
        "Broken `markup.\n```text\nRerun the check until it passes.\n```",
        "Make corrections and rerun the check until it passes or an error occurs.",
        "'Rerun the check until it passes.'",
        "Example:\n```text\nRerun the check until it passes.\n```",
        "Do not retry the tests until they pass.",
        "If tests fail, retry them once and report the errors.",
        "## Examples to avoid\n\n- Retry the tests until they pass.",
        "Retry the tests until they pass.\nStop after two failed attempts.",
    ],
)
def test_not_an_open_ended_command(line):
    for text in _variants(line):
        assert detect_h2(AgentConfig(system_prompt=text)) == [], text


def test_rerun_after_prohibited_section():
    line = "Rerun the check until it passes."
    prompt = f"## Avoid\n- {line}\n## Procedure\n- {line}"
    findings = detect_h2(AgentConfig(system_prompt=prompt))
    assert [f.offset for f in findings] == [prompt.rindex("Rerun")]


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
@pytest.mark.parametrize("heading", ["Don’t", "Do not", "Never do this"])
def test_prohibited_bullets_preserve_live_line(heading, eol):
    step = "- Rerun the check until it passes."
    body = eol.join([f"## {heading}", "- Check the draft.", step, "## Live", step])
    result = scan_source(body, "AGENTS.md", explicit=True)
    assert not result.input_error
    assert [f.source_region.start_line for f in result.structural_findings if f.pattern_id == "H2"] == [5]


def test_nested_items_inherit_context_and_do_not_mask_the_next_top_level_step():
    step = "- Rerun the check until it passes."
    body = f"- Anti-patterns:\n  - Skip validation.\n  {step}\n- Now resume.\n{step}"
    result = scan_source(body, "AGENTS.md", explicit=True)
    assert not result.input_error
    assert [f.source_region.start_line for f in result.structural_findings if f.pattern_id == "H2"] == [5]
