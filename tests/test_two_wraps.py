"""Check two hard wraps against the same instruction on one line."""

from __future__ import annotations

from itertools import combinations
from pathlib import Path

import pytest

from lintlang.patterns import AgentConfig, detect_h2, detect_h4
from lintlang.scanner import scan_file


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
@pytest.mark.parametrize(
    ("sentence", "rule"),
    [
        ("Loop through the task list forever.", "H2"),
        ("Loop through the task list forever until told otherwise.", "H2"),
        ("Loop over incoming events, continuously polling for new ones.", "H2"),
        ("Loop over the queue and do not stop processing forever.", "H2"),
        ("If the tests fail, fix the draft and rerun the tests until they pass.", "H2"),
        ("Always keep track of what the user said before.", "H4"),
        ("Always maintain consistency with the previous session.", "H4"),
        ("Always keep the prior session’s decisions in mind.", "H4"),
        ("Always remember details from before.", "H4"),
        ("Loop through the task list once.", None),
        ("Do not loop through the task list forever.", None),
        ("Always keep responses short.", None),
        ("If the tests fail, rerun the tests until they pass or time runs out.", None),
    ],
)
def test_two_gaps(sentence: str, rule: str | None, eol: str) -> None:
    for first, second in combinations((i for i, ch in enumerate(sentence) if ch == " "), 2):
        prompt = sentence[:first] + eol + sentence[first + 1:second] + eol + sentence[second + 1:]
        config = AgentConfig(system_prompt=prompt)
        actual = [f.pattern_id for f in detect_h2(config) + detect_h4(config)]
        assert actual == ([rule] if rule else []), prompt


@pytest.mark.parametrize(
    "prompt",
    [
        "Loop through the\nqueue\nrun the scheduler forever.",
        "Loop over the\nresults\ncontinuously ping the endpoint.",
        "Loop over the\nqueue\n- forever.",
        "Loop over the\nqueue\nForever log the results.",
        "Loop through the\n\nqueue forever.",
        "Loop through the\r\n  \r\nqueue forever.",
        "Loop through the list.\nRepeat\nforever.",
        "Always keep\nreplies short\nignore previous tasks.",
        "Always keep the\nlist\ncontext is irrelevant.",
        "Always keep replies short.\nCheck the previous\nsession.",
        "Always keep the\nprevious\n# session",
        "Always keep the\n\nsession.",
        "If the tests\n\nfail, rerun the tests until they pass.",
        "Do not\nif the tests\nfail, rerun the tests until they pass.",
        "## Examples\nIf the\ntests fail,\nrerun the tests until they pass.",
    ],
)
def test_hard_boundaries(prompt: str) -> None:
    config = AgentConfig(system_prompt=prompt)
    assert not detect_h2(config)
    assert not detect_h4(config)


def test_twice_wrapped_action_locations() -> None:
    result = scan_file(Path(__file__).parents[1] / "samples/two-wraps.yaml")
    assert not result.input_error
    assert sorted(
        (f.pattern_id, f.source_region.start_line)
        for f in result.structural_findings if f.pattern_id in {"H2", "H4"}
    ) == [("H2", 6), ("H2", 12), ("H4", 2)]
