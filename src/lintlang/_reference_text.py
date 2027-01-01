"""What the wording of an instruction document says about a path (rule H4.5).

Everything here reads text only. `patterns` owns the file system and Git
questions and asks this module which spans of a line are paths, and what the
words right beside one of them say about where it is or whether it exists.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Iterator, Mapping
from typing import NamedTuple

_LIST_MARKER = re.compile(r"^([\s>]*)(?:[-*+]|\d{1,3}[.)])\s+")
_FENCE_LINE = re.compile(r"^((?:[ \t]*>)*)[ \t]*(?:(?:[-*+]|\d{1,3}[.)])[ \t]+)?(`{3,}|~{3,})(.*)$")
_QUOTE = re.compile(r"^(?:[ \t]*>)*")


class Candidate(NamedTuple):
    """One path-like span. ``start``/``end`` cover the text, ``outer_*`` its markup."""

    token: str
    start: int
    end: int
    outer_start: int
    outer_end: int
    kind: str  # "code", "link" or "plain"
    labelled: bool = False


class CodeSpan(NamedTuple):
    """The part of a code span on one line; ``whole`` when it starts and ends there."""

    start: int
    end: int
    inner_start: int
    inner_end: int
    whole: bool


def _blank(text: str, spans: list[tuple[int, int]], fill: str = " ") -> str:
    parts: list[str] = []
    position = 0
    for start, end in sorted(spans):
        if end <= position:
            continue
        start = max(start, position)
        parts += [text[position:start], fill * (end - start)]
        position = end
    return "".join([*parts, text[position:]])


def _indented_code(lines: list[str]) -> list[bool]:
    """Lines of a block indented by four after a blank line, unless a list holds it."""
    result = []
    code = blank = in_list = False
    for index, line in enumerate(lines):
        if line.strip():
            indented = line.startswith(("    ", "\t"))
            code = indented and not in_list and (code or blank or index == 0)
            if not indented:
                in_list = _LIST_MARKER.match(line) is not None or (
                    in_list and (not blank or line.startswith("  "))
                )
        blank = not line.strip()
        result.append(code)
    return result


def code_map(lines: list[str]) -> list[bool]:
    """Lines inside a fenced or an indented code block."""
    indented = _indented_code(lines)
    return [a or b for a, b in zip(fence_map(lines, indented), indented, strict=True)]


def fence_map(lines: list[str], indented: list[bool]) -> list[bool]:
    """Lines inside a fenced block, where only a matching fence closes it.

    A four-backtick block can show a three-backtick one, an opening fence with
    a language cannot close anything, and a block quote ends the fence in it.
    """
    fenced = [False] * len(lines)
    marker = ""
    depth = 0
    for index, line in enumerate(lines):
        quote = _QUOTE.match(line)
        quoted = quote.group().count(">") if quote is not None else 0
        if marker and quoted < depth:
            marker = ""
        match = _FENCE_LINE.match(line)
        if marker:
            fenced[index] = True
            if (
                match is not None
                and quoted == depth
                and match.group(2)[0] == marker[0]
                and len(match.group(2)) >= len(marker)
                and not match.group(3).strip()
            ):
                marker = ""
        elif match is not None and not indented[index] and not (match.group(2)[0] == "`" and "`" in match.group(3)):
            fenced[index] = True
            marker, depth = match.group(2), quoted
    return fenced


def code_spans(lines: list[str], fenced: list[bool]) -> list[list[CodeSpan]]:
    """Code spans per line. A span may cross lines but not a paragraph or list item."""
    result: list[list[CodeSpan]] = [[] for _ in lines]
    group: list[int] = []
    for index, line in enumerate(lines):
        text = line.lstrip(" \t>")
        if fenced[index] or not text or text.startswith(("|", "#")) or _LIST_MARKER.match(line):
            _spans_of_block(lines, group, result)
            group = []
        if not fenced[index] and text:
            group.append(index)
    _spans_of_block(lines, group, result)
    return result


def _spans_of_block(lines: list[str], group: list[int], result: list[list[CodeSpan]]) -> None:
    text = "\n".join(lines[index] for index in group)
    runs = [match.span() for match in re.finditer(r"`+", text)]
    by_length: dict[int, list[int]] = {}
    for number, (start, end) in enumerate(runs):
        by_length.setdefault(end - start, []).append(number)
    starts = [0]
    for index in group:
        starts.append(starts[-1] + len(lines[index]) + 1)
    number = 0
    while number < len(runs):
        start, end = runs[number]
        if start and text[start - 1] == "\\":
            start += 1
        same = by_length.get(end - start, [])
        position = bisect_right(same, number)
        if start == end or position == len(same):
            number += 1
            continue
        number = same[position] + 1
        close_start, close_end = runs[same[position]]
        first = bisect_right(starts, start) - 1
        last = bisect_right(starts, close_start) - 1
        for row in range(first, last + 1):
            base, length = starts[row], len(lines[group[row]])
            result[group[row]].append(CodeSpan(
                max(start - base, 0), min(close_end - base, length),
                max(end - base, 0), min(close_start - base, length), first == last,
            ))


def without_comments(lines: list[str], fenced: list[bool], spans: list[list[CodeSpan]]) -> list[str]:
    """The same lines with HTML comments blanked, columns preserved."""
    result = list(lines)
    last_close = max((i for i, line in enumerate(lines) if "-->" in line and not fenced[i]), default=-1)
    inside = False
    for index, line in enumerate(lines):
        if fenced[index] or (not inside and "<!--" not in line):
            continue
        # Inside code `<!--` is text; `-->` still ends a comment that began earlier.
        opened = _blank(line, [(span.start, span.end) for span in spans[index]], "\0")
        final = line.rfind("-->")
        comments: list[tuple[int, int]] = []
        position = 0
        while True:
            if inside:
                close = line.find("-->", position) if position <= final else -1
                end = len(line) if close < 0 else close + 3
                comments.append((position, end))
                if close < 0:
                    break
                inside, position = False, end
            start = opened.find("<!--", position)
            if start < 0 or last_close < index or (last_close == index and final < start):
                break  # none, or never closed: not a comment
            inside, position = True, start
        result[index] = _blank(line, comments)
    return result


# ── Which spans are paths ──────────────────────────────────────────

_INLINE_LINK = re.compile(r"\]\(\s*<?([^()\s<>]+)>?(?:\s+(?:\"[^\"\n]*\"|'[^'\n]*'))?\s*\)")
_REFERENCE_LINK = re.compile(r"\]\[([^\[\]\n]*)\]")
_DEFINITION = re.compile(r"^ {0,3}\[([^\[\]\n^][^\[\]\n]*)\]:\s*<?([^\s<>]+)>?")
_LABEL = re.compile(r"\[([^\[\]\n]+)\]")
_LABEL_LIMIT = 400


def definitions(lines: list[str], fenced: list[bool]) -> dict[str, int]:
    """Labels of the reference-style links in use, with the line that defines each.

    The first definition of a label wins, and an unused one leads nowhere.
    """
    defined: dict[str, int] = {}
    used: set[str] = set()
    for index, line in enumerate(lines):
        if fenced[index] or "[" not in line:
            continue
        match = _DEFINITION.match(line)
        if match is not None:
            defined.setdefault(match.group(1).strip().casefold(), index)
        used.update(
            label.group(1).strip().casefold() for label in _LABEL.finditer(line, match.end() if match is not None else 0)
        )
    return {label: index for label, index in defined.items() if label in used}


def _label_start(masked: str, close: int) -> int | None:
    depth = 0
    for index in range(close - 1, max(-1, close - _LABEL_LIMIT), -1):
        if masked[index] == "]":
            depth += 1
        elif masked[index] == "[":
            if depth == 0:
                return index
            depth -= 1
    return None


# A path in running text counts only where a list item starts with it.
_PLAIN_ITEM = re.compile(r"\s*(?:[-*+]|\d{1,3}[.)])\s+(?:\[[ xX]\]\s+)?(\*\*)?(?=[\w.])")
_PLAIN_PATH = re.compile(r"(?:\./)?[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+")


def candidates(line: str, index: int, spans: list[CodeSpan], defined: Mapping[str, int]) -> list[Candidate]:
    """Path-like spans of one line, left to right.

    A link contributes its target and never its label: the target is what the
    reader opens, whatever the label is spelled like.
    """
    masked = _blank(line, [(span.start, span.end) for span in spans], "\0")
    found: list[Candidate] = []
    labels: list[tuple[int, int]] = []
    links: list[tuple[int, int]] = []
    for match in _INLINE_LINK.finditer(masked):
        start = _label_start(masked, match.start())
        labelled = start is not None and (start == 0 or masked[start - 1] != "\\") and match.start() > start + 1
        opening = match.start() if start is None else start
        labels.append((opening, match.start()))
        links.append((opening, match.end()))
        found.append(Candidate(
            match.group(1), match.start(1), match.end(1), match.start(), match.end(), "link", labelled
        ))
    for match in _REFERENCE_LINK.finditer(masked):
        start = _label_start(masked, match.start())
        if start is None:
            continue
        name = line[match.start(1) : match.end(1)] or line[start + 1 : match.start()]
        if name.strip().casefold() in defined:
            labels.append((start, match.start()))
            links.append((start, match.end()))
    definition = _DEFINITION.match(line)
    if definition is not None:
        if defined.get(definition.group(1).strip().casefold()) == index:
            found.append(Candidate(
                definition.group(2), *definition.span(2), *definition.span(), "link", True
            ))
        links.append(definition.span())
        labels.append(definition.span(1))
    ordered = sorted(labels)
    cursor = 0
    for span in spans:
        if not span.whole:
            continue
        while cursor < len(ordered) and ordered[cursor][1] < span.end:
            cursor += 1
        if cursor < len(ordered) and ordered[cursor][0] <= span.start:
            continue
        # A label that began on the line above ends right here.
        if line.startswith(("](", "]["), span.end) and _label_start(masked, span.end) is None:
            continue
        shortcut = span.start and line[span.start - 1] == "[" and line.startswith("]", span.end)
        if shortcut and line[span.start : span.end].strip().casefold() in defined:
            continue
        found.append(Candidate(
            line[span.inner_start : span.inner_end], span.inner_start, span.inner_end, span.start, span.end, "code"
        ))
    item = _PLAIN_ITEM.match(line)
    path = _PLAIN_PATH.match(line, item.end()) if item is not None else None
    if item is not None and path is not None:
        token = path.group().rstrip(".")
        end = path.start() + len(token)
        rest = line[end:].removeprefix("**" if item.group(1) else "")
        if not rest.startswith(tuple("/*<{$[(=%@~\\`\"'+&?|")):
            found.append(Candidate(token, path.start(), end, path.start(), end, "plain"))
    return sorted(found, key=lambda item: item.start)


_IMPORT = re.compile(r"(?:^|(?<=\s))@((?:[^\s\\]|\\ )+)")


def imports(
    lines: list[str], fenced: list[bool], spans: list[list[CodeSpan]]
) -> Iterator[tuple[int, int, int, str]]:
    """``@path`` imports as Claude Code reads them: (line index, start, end, path).

    Code spans and code blocks are not parsed, ``\\ `` stands for a space, and
    an ``@`` inside a word or after a quote is not an import. Home, absolute and
    Windows paths are left out: this checkout cannot say whether they exist.
    https://code.claude.com/docs/en/memory#import-additional-files
    """
    for index, line in enumerate(lines):
        if fenced[index] or "@" not in line:
            continue
        masked = _blank(line, [(span.start, span.end) for span in spans[index]], "\0")
        for match in _IMPORT.finditer(masked):
            raw = match.group(1).rstrip(".,;:!?)]}*_\"'")
            token = raw.replace("\\ ", " ").split("#", 1)[0]
            if token and not re.search(r"^[~/]|[\0\\:*?<>{}$|\[(]|@|\.\.\.", token):
                yield index, match.start(), match.start(1) + len(raw), token


# ── What the words right beside a path say ──────────────────────────

_OTHER_PATHS = r"(?:[\s,(]|\b(?:or|and|either|both|a|an|the|legacy|file)\b|`[^`\n]+`)*"
# "If `x` exists", "if `x` or `y` exists", "if `x` (or `y`) exists": only
# other paths may sit between the condition, this path, and the verb.
_CONDITION_BEFORE = re.compile(rf"(?<!`)\b(?:if|when|whether)\b{_OTHER_PATHS}$", re.IGNORECASE)
# "if `x` exists (or `y`, in older setups)": the verb came before this path.
_CONDITION_CONTINUED = re.compile(
    rf"(?<!`)\b(?:if|when|whether)\b{_OTHER_PATHS}\bexists?\s*\(or\b{_OTHER_PATHS}$", re.IGNORECASE
)
_EXISTS_AFTER = re.compile(
    r"^(?:\s*\([^()]*\))?(?:[\s,)]|\b(?:or|and|file)\b|`[^`\n]+`)*\b(?:exists?|(?:is|are) (?:present|available))\b",
    re.IGNORECASE,
)
# "`x` if that file exists", "`x`, when present". "When available memory is
# low" sets a condition on something else.
_IF_IT_EXISTS = re.compile(
    r"^(?:[\s,;:()\[*_—–-]|\b(?:or|and|only)\b|`[^`\n]+`)*\b(?:if|when|where|whenever)\s+"
    r"(?:(?:(?:it|they|this|that|these|those)(?:\s+(?:file|document|path)s?)?|the\s+(?:file|document|path)s?)\s+)?"
    r"(?:is\s+|are\s+)?(?:exists?\b|(?:present|available)\b"
    r"(?=[*_\"']*\s*(?:[.,;:)\]|—–]|$|(?:and|at|by|for|from|here|in|on|or|then|there|under)\b)))"
    # "`x` and, when available, `y`" sets the condition on `y`.
    r"(?![\s,]*[`\[])",
    re.IGNORECASE,
)
_WINDOW = 300


def asks_if_it_exists(before: str, after: str) -> bool:
    """The sentence asks whether the path exists instead of asserting it."""
    before, after = before[-_WINDOW:], after[:_WINDOW]
    return (
        _IF_IT_EXISTS.search(after) is not None
        or _CONDITION_CONTINUED.search(before) is not None
        or (_CONDITION_BEFORE.search(before) is not None and _EXISTS_AFTER.search(after) is not None)
    )


_INSTALLED_PACKAGE = re.compile(
    r"^[\s`*_]*(?:in|inside|of|from|within)\s+(?:the|that|this|an?)\s+installed\s+(?:[`\w@/.-]+\s+)?package\b", re.IGNORECASE
)


def is_in_installed_package(token: str, after: str) -> bool:
    return not {"node_modules", "site-packages"}.isdisjoint(token.split("/")) or (
        _INSTALLED_PACKAGE.search(after[:_WINDOW]) is not None
    )


_REPOSITORY = (
    r"(?:in|from|of|at)\s+(?:the\s+)?(?:"
    r"(?:\[[^\[\]\n]*\]\()?<?(?:https?://)?(?:www\.)?(?:github|gitlab)\.com/(?P<url>[\w-]+/[\w.-]+)[^\s)>]*[)>]*"
    r"|(?:repo|repository)\s+[*_]*`(?P<repo>[A-Za-z0-9][\w.-]*(?:/[\w.-]+)?)`"
    # Without the word, `origin/main` and `client/server` look like a repository too.
    r"|[*_]*`(?P<name>[A-Za-z0-9][\w.-]*(?:/[\w.-]+)?)`[*_]*\s+(?:repo|repository)\b)"
)
# The repository follows the path, comes just before it, or opens the clause it is in.
_REPOSITORY_AFTER = re.compile(rf"^(?:[\s,()*_]|\b(?:or|and)\b|`[^`\n]+`)*?\b{_REPOSITORY}", re.IGNORECASE)
_REPOSITORY_BEFORE = re.compile(rf"\b{_REPOSITORY}(?:\s+(?:repo|repository)\b)?[\s:,(*→-]*$", re.IGNORECASE)
_REPOSITORY_OPENS = re.compile(rf"^[\s*_>-]*(?:\d+[.)]\s*)?{_REPOSITORY},?[^,;:]*$", re.IGNORECASE)


def repositories(before: str, after: str) -> Iterator[str]:
    """Repositories that the words beside the path name for it, as `owner/name` or `name`."""
    for match in (
        _REPOSITORY_AFTER.search(after[:_WINDOW]), _REPOSITORY_BEFORE.search(before[-_WINDOW:]),
        _REPOSITORY_OPENS.search(before) if len(before) <= _WINDOW else None,
    ):
        if match is not None and match.lastgroup is not None:
            yield match.group(match.lastgroup).rstrip(".").removesuffix(".git")


# The MM of SUMMARY is no month: without a year beside them, the letters stand alone.
# A time can follow, as in YYYY-MM-DDT00 and YYYY-MM-DDZ.
_DATE = re.compile(r"(?:MM|DD)*YYYY(?:MM|DD)*|(?<![A-Z])(?:MM|DD)+(?![A-SU-Y]|[TZ][A-Z])")


def dated_name(name: str) -> re.Pattern[str] | None:
    """`vYYYY_MM_DD.py` as a pattern for the same name with a real date."""
    if "YYYY" not in name:
        return None
    def digits(date: re.Match[str]) -> str:
        return date.group().replace("YYYY", r"\d{4}").replace("MM", r"\d{2}").replace("DD", r"\d{2}")

    return re.compile(_DATE.sub(digits, re.escape(name)))


# Only the shell's own redirection: what `-o` means depends on the program.
_REDIRECTED = re.compile(r"(?<![-=<>\w])>{1,2}\s*[\"']?([^\s\"'`;|&()<>]+)")


def redirect_targets(lines: list[str], fenced: list[bool], spans: list[list[CodeSpan]]) -> set[str]:
    """Paths that a shell command shown in the document writes with `>`."""
    written: set[str] = set()
    for index, line in enumerate(lines):
        if ">" not in line:
            continue
        texts = [line.lstrip(" \t>")] if fenced[index] else [line[span.inner_start : span.inner_end] for span in spans[index]]
        for text in texts:
            written.update(match.group(1).removeprefix("./") for match in _REDIRECTED.finditer(text))
    return written
