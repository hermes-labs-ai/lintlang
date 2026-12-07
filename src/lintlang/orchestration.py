"""Conservative checks across separately scanned instruction documents."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from .models import Finding, Severity, SourceRegion
from .parsers import read_file_text

if TYPE_CHECKING:
    from .scanner import ScanResult

_LIST_PREFIX = r"(?:[-*+]\s+|\d+[.)]\s+)?"
_SUBJECT = r"(?:you\s+)?"
_NEGATIVE_DIRECTIVE = re.compile(
    rf"^{_LIST_PREFIX}{_SUBJECT}(?:must\s+not|mustn['’]t|should\s+not|shouldn['’]t|"
    r"do\s+not|don['’]t|never)\s+(?P<action>.+?)\s*[.!?]?$",
    re.IGNORECASE,
)
_POSITIVE_DIRECTIVE = re.compile(
    rf"^{_LIST_PREFIX}{_SUBJECT}(?:always|must|should|shall|do)\s+(?P<action>.+?)\s*[.!?]?$",
    re.IGNORECASE,
)
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_FENCE_CLOSE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*$")
_HEADING = re.compile(r"^ {0,3}#{1,6}(?:\s|$)")
_EXAMPLE_HEADING = re.compile(r"^(?:#{1,6}\s*)?(?:examples?|for example|e\.g\.)\s*:?\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class _Directive:
    source_key: str
    source_path: str
    line: int
    action: str
    positive: bool
    text: str


def _strip_html_comments(line: str, in_comment: bool) -> tuple[str, bool]:
    visible: list[str] = []
    cursor = 0
    while True:
        if in_comment:
            end = line.find("-->", cursor)
            if end < 0:
                return "".join(visible), True
            cursor = end + 3
            in_comment = False
            continue

        start = line.find("<!--", cursor)
        if start < 0:
            visible.append(line[cursor:])
            return "".join(visible), False
        visible.append(line[cursor:start])
        cursor = start + 4
        in_comment = True


def _extract_directives(text: str, source_key: str, source_path: str) -> list[_Directive]:
    directives: list[_Directive] = []
    fence_char: str | None = None
    fence_width = 0
    in_comment = False
    in_example = False

    for line_number, line in enumerate(text.splitlines(), start=1):
        fence = _FENCE.match(line)
        if fence_char is not None:
            close = _FENCE_CLOSE.match(line)
            if close is not None and close.group(1)[0] == fence_char and len(close.group(1)) >= fence_width:
                fence_char = None
            continue
        if fence is not None:
            fence_char = fence.group(1)[0]
            fence_width = len(fence.group(1))
            continue

        had_comment = in_comment or "<!--" in line or "-->" in line
        visible, in_comment = _strip_html_comments(line, in_comment)
        if had_comment:
            continue
        stripped = visible.strip()
        if not stripped:
            continue
        if _EXAMPLE_HEADING.fullmatch(stripped):
            in_example = True
            continue
        if _HEADING.match(stripped):
            in_example = False
            continue
        if in_example or stripped.startswith(">") or "`" in stripped:
            continue

        match = _NEGATIVE_DIRECTIVE.fullmatch(stripped)
        positive = False
        if match is None:
            match = _POSITIVE_DIRECTIVE.fullmatch(stripped)
            positive = True
        if match is None:
            continue

        action = " ".join(match.group("action").casefold().split()).rstrip(".!?")
        if action:
            directives.append(
                _Directive(source_key, source_path, line_number, action, positive, stripped)
            )
    return directives


def detect_cross_file_conflicts(
    results: Mapping[str, ScanResult],
) -> tuple[list[tuple[str, Finding]], list[tuple[str, str]]]:
    """Find explicit opposite directives with the same action across files.

    Only scanned instruction/system-prompt files are read. The check is
    opt-in, exact-text based, and deliberately does not infer semantic
    equivalence or combine directives from the same file.
    """
    directives: list[_Directive] = []
    errors: list[tuple[str, str]] = []
    seen_sources: set[Path] = set()

    for key, result in sorted(results.items()):
        if result.input_error is not None or result.skipped is not None:
            continue
        if not (result.inspected.get("instructions") or result.inspected.get("system_prompt")):
            continue

        path = Path(result.file)
        if path.suffix.lower() == ".py":
            continue
        try:
            resolved = path.resolve(strict=True)
            if resolved in seen_sources:
                continue
            seen_sources.add(resolved)
            text = read_file_text(path)
        except (OSError, RuntimeError, UnicodeError) as error:
            errors.append((key, f"Could not read for cross-file analysis: {error}"))
            continue
        directives.extend(_extract_directives(text, key, path.as_posix()))

    grouped: dict[str, dict[bool, list[_Directive]]] = {}
    seen_directives: set[tuple[str, str, bool]] = set()
    for directive in directives:
        identity = (directive.source_path, directive.action, directive.positive)
        if identity in seen_directives:
            continue
        seen_directives.add(identity)
        grouped.setdefault(directive.action, {True: [], False: []})[directive.positive].append(directive)

    findings: list[tuple[str, Finding]] = []
    for action in sorted(grouped):
        positive = grouped[action][True]
        negative = grouped[action][False]
        for affirmative in positive:
            for prohibition in negative:
                if affirmative.source_path == prohibition.source_path:
                    continue
                first, second = sorted(
                    (affirmative, prohibition),
                    key=lambda item: (item.source_path, item.line),
                )
                findings.append(
                    (
                        first.source_key,
                        Finding(
                            pattern_id="O1",
                            pattern_name="Cross-file Instruction Conflict",
                            severity=Severity.MEDIUM,
                            location=(
                                f"{first.source_path}:{first.line} vs "
                                f"{second.source_path}:{second.line}"
                            ),
                            description=(
                                "Two instruction files give opposite explicit directives "
                                f"for the same action: {first.text!r} and {second.text!r}."
                            ),
                            suggestion=(
                                "Review both instructions and reconcile them, or state the "
                                "conditions that make each one apply."
                            ),
                            evidence=f"{first.text} | {second.text}",
                            source_region=SourceRegion(first.line, first.line),
                        ),
                    )
                )

    findings.sort(key=lambda item: (item[1].location, item[0]))
    return findings, errors
