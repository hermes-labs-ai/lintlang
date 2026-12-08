"""Conservative checks across separately scanned instruction documents."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from .models import Finding, Severity, SourceRegion
from .parsers import parse_text, read_file_text

if TYPE_CHECKING:
    from .scanner import ScanResult

_LIST_PREFIX = r"(?:[-*+]\s+|\d+[.)]\s+)?"
_SUBJECT = r"(?:you\s+)?"
_NEGATIVE_DIRECTIVE = re.compile(
    rf"^{_LIST_PREFIX}{_SUBJECT}(?:must\s+not|mustn['’]t|should\s+not|shouldn['’]t|"
    r"shall\s+not|do\s+not|don['’]t|never)\s+(?P<action>.+?)\s*[.!?]?$",
    re.IGNORECASE,
)
_POSITIVE_DIRECTIVE = re.compile(
    rf"^{_LIST_PREFIX}{_SUBJECT}(?:always|must|should|shall|do)\s+(?P<action>.+?)\s*[.!?]?$",
    re.IGNORECASE,
)
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_FENCE_CLOSE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*$")
_HEADING = re.compile(r"^ {0,3}(#{1,6})(?:\s|$)")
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


def _extract_directives(
    lines: list[str], first_line: int, source_key: str, source_path: str,
) -> list[_Directive]:
    directives: list[_Directive] = []
    fence_char: str | None = None
    fence_width = 0
    in_comment = False
    example_depth: int | None = None

    for line_number, line in enumerate(lines, start=first_line):
        if fence_char is not None:
            close = _FENCE_CLOSE.match(line)
            if close is not None and close.group(1)[0] == fence_char and len(close.group(1)) >= fence_width:
                fence_char = None
            continue
        had_comment = in_comment or "<!--" in line or "-->" in line
        visible, in_comment = _strip_html_comments(line, in_comment)
        if had_comment:
            continue
        fence = _FENCE.match(visible)
        if fence is not None:
            fence_char = fence.group(1)[0]
            fence_width = len(fence.group(1))
            continue
        if visible.startswith(("    ", "\t")):
            continue
        stripped = visible.strip()
        if not stripped:
            continue
        heading = _HEADING.match(visible)
        if _EXAMPLE_HEADING.fullmatch(stripped):
            depth = len(heading.group(1)) if heading is not None else 6
            example_depth = depth if example_depth is None else min(example_depth, depth)
            continue
        if heading is not None:
            if example_depth is not None and len(heading.group(1)) <= example_depth:
                example_depth = None
            continue
        if example_depth is not None or stripped.startswith(">") or "`" in stripped:
            continue

        match = _NEGATIVE_DIRECTIVE.fullmatch(stripped)
        positive = False
        if match is None:
            match = _POSITIVE_DIRECTIVE.fullmatch(stripped)
            positive = True
        if match is None:
            continue

        action = " ".join(match.group("action").split()).rstrip(".!?")
        if action:
            directives.append(
                _Directive(source_key, source_path, line_number, action, positive, stripped)
            )
    return directives


def detect_cross_file_conflicts(
    results: Mapping[str, ScanResult], *, baseline_root: Path | None = None,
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
        if path.suffix.lower() not in {".md", ".markdown", ".mdc", ".txt", ".prompt"}:
            continue
        try:
            resolved = path.resolve(strict=True)
            if resolved in seen_sources:
                continue
            seen_sources.add(resolved)
            text = read_file_text(path)
            offset = parse_text(text, source_file=str(path)).prompt_line_offset
            source_path = (
                resolved.relative_to(baseline_root.resolve()).as_posix()
                if baseline_root is not None
                else path.as_posix()
            )
        except (OSError, RuntimeError, ValueError) as error:
            errors.append((key, f"Could not read for cross-file analysis: {error}"))
            continue
        directives.extend(_extract_directives(text.splitlines()[offset:], offset + 1, key, source_path))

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
