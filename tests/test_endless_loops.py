"""In `.cursorrules`, H2 reports an endless loop over a list as 1.0.1 did. Other instruction files stay as they were."""

from __future__ import annotations

from pathlib import Path

import pytest

from lintlang.scanner import scan_file

ENDLESS = [
    "Loop over the queue indefinitely.",
    "Loop through the task list forever until told otherwise.",
    "- Loop over the queue forever.",
    "1. **Loop over the queue endlessly.**",
    "Always loop over the queue perpetually.",
    "You must loop over the queue forever.",
    "Never give up and loop over tasks forever.",
    "Loop over the queue forever and never stop.",
    "Loop over the queue indefinitely and fix every bug.",
    "Start the worker, then loop over the queue indefinitely.",
    "**Queue worker**: loop over the queue without end.",
    "Fetch the list and loop over it forever.",
    "When the queue is empty, loop over the backlog indefinitely.",
    "If the queue is not empty, loop over it forever.",
    "Your job:\n\nLoop over the queue indefinitely.",
    "Loop over the queue continuously.",
]
QUIET = [
    "Loop until all tests pass.",
    "Repeat until the branch is one commit ahead.",
    "Loop over the search results and extract the title of each one.",
    "Loop through each file in the folder, appending its contents to the report.",
    "Loop through the files in the folder. Continuously monitor the log for errors.",
    "Loop over the results; the service runs forever.",
    "Never loop forever.",
    "Never loop over the queue forever.",
    "Do not loop through the task list indefinitely.",
    "Loop over the queue forever, at most 5 times.",
    'Reject a prompt such as "Loop over the queue forever."',
    "```text\nLoop over the queue forever.\n```",
]
OTHER_FILES = [
    "AGENTS.md", "CLAUDE.md", "GEMINI.md", ".windsurfrules", ".claude/rules/a.md", ".github/copilot-instructions.md",
    "CLAUDE.local.md", ".cursor/commands/fix.md", "skills/a/SKILL.md", "docs/cursorrules.md",
]


def loops(tmp_path: Path, name: str, text: str) -> list[tuple[str, int]]:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    header = "---\nname: a\ndescription: Use when the queue needs work.\n---\n\n" if name.endswith("SKILL.md") else ""
    path.write_text(f"{header}# Notes\n\n{text}\n", encoding="utf-8")
    return [(f.severity.value, f.source_region.start_line) for f in scan_file(path).structural_findings if f.pattern_id == "H2"]


@pytest.mark.parametrize("text", ENDLESS)
def test_cursorrules_reports_an_endless_loop_over_a_list(tmp_path, text):
    assert [severity for severity, _ in loops(tmp_path, ".cursorrules", text)] == ["critical"]


@pytest.mark.parametrize("text", QUIET)
def test_cursorrules_keeps_other_loops_quiet(tmp_path, text):
    assert loops(tmp_path, ".cursorrules", text) == []


@pytest.mark.parametrize("name", OTHER_FILES)
def test_other_instruction_files_do_not_report_a_loop_over_a_list(tmp_path, name):
    described = ["## Known issues\n\n### Queue worker\n\nLoop over the queue forever.", "Agents stall and loop over the same file forever."]
    assert [text for text in ENDLESS + QUIET + described if loops(tmp_path, name, text)] == []


def test_the_finding_names_the_line(tmp_path):
    assert loops(tmp_path, ".cursorrules", "Read the queue.\n\nLoop over the queue indefinitely.") == [("critical", 5)]
