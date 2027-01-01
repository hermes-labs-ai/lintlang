"""Conservative checks across separately scanned instruction documents."""

from __future__ import annotations

import json
import re
from bisect import bisect_right
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from ._imports import imported_files
from ._instruction_scope import InstructionScope, instruction_scope, scopes_overlap
from .models import Finding, Severity, SourceRegion
from .parsers import is_instruction_text_path, parse_text, read_file_text

if TYPE_CHECKING:
    from .scanner import ScanResult

_LIST_PREFIX = r"(?:[-*+]\s+|\d+[.)]\s+)?"
_SUBJECT = r"(?:you\s+)?"
_POSITIVE = r"(?:always|must|should|shall|do)"
_NEGATIVE = r"(?:(?:must|should|shall|do)\s+not|mustn['’]t|shouldn['’]t|don['’]t|never)"
_LEAD = rf"{_LIST_PREFIX}{_SUBJECT}(?:{_NEGATIVE}|{_POSITIVE})"
_DIRECTIVE_START = re.compile(rf"^{_LEAD}(?:\s|$)", re.IGNORECASE)
_INCOMPLETE = re.compile(rf"(?:{_LIST_PREFIX}you|{_LEAD})", re.IGNORECASE)
_NEGATIVE_DIRECTIVE = re.compile(
    rf"^{_LIST_PREFIX}{_SUBJECT}{_NEGATIVE}\s+(?P<action>.+?)\s*[.!?]?$",
    re.IGNORECASE,
)
_POSITIVE_DIRECTIVE = re.compile(
    rf"^{_LIST_PREFIX}{_SUBJECT}{_POSITIVE}\s+(?P<action>.+?)\s*[.!?]?$",
    re.IGNORECASE,
)
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_FENCE_CLOSE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*$")
_LIST_ITEM = re.compile(r" {0,3}(?:[-*+]|[0-9]{1,9}[.)])(?: {1,4}(?! )| )")
_QUOTE = re.compile(r" {0,3}> ?")
_EMPTY_ITEM = re.compile(r" {0,3}(?:[-*+]|[0-9]{1,9}[.)]) *$")
_LINK_DEFINITION = re.compile(r" {0,3}\[[^\[\]]+\]: *\S")
_HTML_TAG = re.compile(r" {0,3}<(/?)[A-Za-z][A-Za-z0-9-]*")
_HTML_ATTR = re.compile(
    r""" +[A-Za-z_:][A-Za-z0-9_.:-]*(?: *= *(?:"[^"]*"|'[^']*'|[^\s"'=<>`]+))?"""
)
_COMMENT_END = re.compile("-->")
_HTML_BLANK = re.compile(r"^ *$")
_PROMPT_TAG = re.compile(r" {0,3}<(p|pre|script|style|textarea)(?=[ />])", re.I | re.ASCII)
_PARAGRAPH_END = re.compile(r"</p *>", re.I | re.ASCII)
# In instruction documents a standalone prompt closer outside a quote
# resumes the surrounding prompt. Quoted closers are still literal text.
_PROMPT_CLOSE = re.compile(r" {0,3}</(?:examples?|instructions|rules|context|style) *> *", re.I | re.ASCII)
_EXAMPLE_TAG = re.compile(r"<(/?)(examples?)(?=[ />])", re.I | re.ASCII)
# CommonMark HTML blocks that end at a delimiter, even across blank lines.
_HTML_DELIMITERS = (
    (re.compile(r" {0,3}<(?:pre|script|style|textarea)(?: |>|$)", re.I | re.ASCII),
     re.compile(r"</(?:pre|script|style|textarea)>", re.I | re.ASCII)),
    (re.compile(r" {0,3}<!--"), _COMMENT_END),
    (re.compile(r" {0,3}<\?"), re.compile(r"\?>")),
    (re.compile(r" {0,3}<![A-Za-z]"), re.compile(">")),
    (re.compile(r" {0,3}<!\[CDATA\["), re.compile(r"\]\]>")),
)
_HTML_BLOCK = re.compile(
    r" {0,3}</?(?:address|article|aside|base|basefont|blockquote|body|caption|center|col|colgroup|"
    r"dd|details|dialog|dir|div|dl|dt|fieldset|figcaption|figure|footer|form|frame|frameset|h[1-6]|"
    r"head|header|hr|html|iframe|legend|li|link|main|menu|menuitem|nav|noframes|ol|optgroup|option|"
    r"p|param|search|section|summary|table|tbody|td|tfoot|th|thead|title|tr|track|ul)(?: |/?>|$)",
    re.IGNORECASE | re.ASCII,
)
_SETEXT_UNDERLINE = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")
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
    alternative: bool = False
    words: tuple[_Word, ...] = ()


def _strip_html_comments(line: str, in_comment: bool, *, markdown: bool = True) -> tuple[str, bool]:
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
        # The short forms <!--> and <!---> close on the same line.
        cursor = start + (2 if markdown else 4)
        in_comment = True


def _break_start(line: str) -> int:
    """Earliest possible thematic break after any list or quote markers."""
    # Check the suffix once. Repeatedly matching from every nested marker
    # would cost quadratic time on a long list ending in ordinary text.
    token = line.rstrip(" ")[-1:]
    if token in {"-", "*", "_"}:
        start = len(line.rstrip(" " + token))
        if line.count(token, start) >= 3:
            return start
    return len(line) + 1


def _opens_fence(line: str, *, markdown: bool = True) -> str:
    match = _FENCE.match(line)
    if match is None:
        return ""
    # Backticks in the info string make this an inline span.
    if markdown and match.group(1).startswith("`") and "`" in line[match.end():]:
        return ""
    return match.group(1)


def _interrupts_paragraph(item: re.Match[str]) -> bool:
    # Only 1 can open an ordered list inside an existing paragraph.
    marker = item[0].strip()
    return not marker[0].isdigit() or int(marker[:-1]) == 1


def _html_terminator(body: str) -> re.Pattern[str] | None:
    return next((end for start, end in _HTML_DELIMITERS if start.match(body)), None)


def _html_block_end(body: str, paragraph: bool) -> re.Pattern[str] | None:
    """Return the end condition of a CommonMark HTML block, if one starts."""
    if end := _html_terminator(body):
        return end
    if _HTML_BLOCK.match(body):
        return _HTML_BLANK
    # Generic tags must stand alone and cannot interrupt a paragraph.
    # Consume one attribute at a time to avoid backtracking over a long
    # sequence of attributes on a malformed tag.
    if paragraph or not (tag := _HTML_TAG.match(body)):
        return None
    pos = tag.end()
    closing = tag.group(1)
    if not closing:
        while attr := _HTML_ATTR.match(body, pos):
            pos = attr.end()
    tail = body[pos:].strip(" ")
    if tail == ">" or (not closing and tail == "/>"):
        return _HTML_BLANK
    return None


def _example_pairs(lines: list[str]) -> dict[int, tuple[int, int]]:
    """Pair explicit example blocks once. An unmatched opener is ordinary text."""
    stack: list[tuple[str, int, int]] = []
    counts = {"example": 0, "examples": 0}
    context = _Quote()
    last_comment_end = next((i for i in reversed(range(len(lines))) if "-->" in lines[i]), -1)

    def pop() -> int:
        name, opening, _ = stack.pop()
        counts[name] -= 1
        return opening

    pairs: dict[int, tuple[int, int]] = {}
    for index, line in enumerate(lines):
        block = line.expandtabs(4)
        pos = len(block) - len(block.lstrip(" "))
        if pos < len(block):
            while stack and pos < stack[-1][2]:
                pop()
        # Use one Markdown container stack. Only a tag outside a quoted
        # paragraph, literal, comment or code block can delimit an example.
        owner = context.consume(block, 0, _break_start(block), examples=True)
        # A literal sample may itself contain an unclosed comment marker.
        # Only a closed comment can hide the end of the enclosing example.
        if stack and index >= last_comment_end and context.html_end is _COMMENT_END:
            context.html_end = None
        if owner is None:
            continue
        pos = max(pos, owner)
        # Count only block-leading openers, never prose mentioning a tag.
        # A closer may follow text on its opener's line. Elsewhere require
        # a leading closer so a quoted or inline mention cannot hide rules.
        next_open = pos
        for tag in _EXAMPLE_TAG.finditer(block, pos):
            name = tag[2].lower()
            end = tag.end()
            if tag[1]:
                while end < len(block) and block[end] == " ":
                    end += 1
                if not counts[name] or not block.startswith(">", end):
                    continue
                if tag.start() == next_open or (
                    tag.start() > next_open and stack[-1][:2] == (name, index)
                ):
                    # Ignore unmatched inner tags without rescanning the stack
                    # for every stray closer. Each entry is popped at most once.
                    while stack[-1][0] != name:
                        pop()
                    start = pop()
                    next_open = end + 1
                    pairs[start] = index, next_open
            elif tag.start() == next_open:
                while attr := _HTML_ATTR.match(block, end):
                    end = attr.end()
                while end < len(block) and block[end] == " ":
                    end += 1
                if block.startswith(">", end) and block[end - 1] != "/":
                    stack.append((name, index, owner))
                    counts[name] += 1
                    next_open = end + 1
    return pairs


def _prompt_html_end(body: str) -> re.Pattern[str] | None:
    """Keep instructions inside prompt wrappers visible, even without blank lines."""
    # Unlike block quotes, XML wrappers and layout tags are not evidence
    # that following instructions are examples. Only skip explicit literals,
    # comments (handled separately), and HTML paragraphs with actual text.
    if tag := _PROMPT_TAG.match(body):
        pos = tag.end()
        while attr := _HTML_ATTR.match(body, pos):
            pos = attr.end()
        tail = body[pos:].lstrip(" ")
        if not tail.startswith(">") or body[:pos].rstrip().endswith("/"):
            return None
        name = tag[1].lower()
        if name == "p":
            return _PARAGRAPH_END if tail[1:].strip() else None
        if name == "style" and pos == tag.end():
            # Prompt writers use bare style sections for tone instructions.
            return None
    if body.lstrip(" ").startswith("<!--"):
        return None
    return _html_terminator(body)


def _consume_prompt_html(
    body: str, end: re.Pattern[str], in_comment: bool,
) -> tuple[re.Pattern[str] | None, bool]:
    if end is _PARAGRAPH_END:
        visible, in_comment = _strip_html_comments(body, in_comment)
        if not body.strip() or end.search(visible):
            return None, in_comment
    elif close := end.search(body):
        # Comment markers inside literal text have no effect after it ends.
        _, in_comment = _strip_html_comments(body[close.end():], False)
        return None, in_comment
    return end, in_comment


def _continues_paragraph(
    body: str, *, outdented_item: bool = False, quoted: bool = False,
) -> bool:
    """A blank line or interrupting block ends lazy continuation."""
    # A wide ordered marker may leave four or more spaces on an
    # outdent. Check interruption relative to the item's content, but
    # keep the three-space limit for opening a sibling list.
    probe = body.lstrip(" ") if outdented_item else body
    return (
        bool(probe.strip()) and _break_start(probe) > 0
        and not _LIST_ITEM.match(body) and not _EMPTY_ITEM.fullmatch(body)
        and not _QUOTE.match(probe) and not _HEADING.match(probe)
        and (quoted or not _PROMPT_CLOSE.fullmatch(body))
        and not _opens_fence(probe) and not _html_terminator(probe) and not _HTML_BLOCK.match(probe)
    )


@dataclass
class _Quote:
    """Only a quoted paragraph can continue without another quote marker."""

    # Each frame requires either a quote marker (None) or an item's
    # continuation indentation relative to the preceding frame.
    containers: list[int | None] = field(default_factory=list)
    last_quote: int = -1
    empty_item: bool = False
    paragraph: bool = False
    fence: str = ""
    html_end: re.Pattern[str] | None = None
    layout: bool = False

    def consume(self, block: str, pos: int, thematic: int, *, examples: bool = False) -> int | None:
        """Advance one Markdown block. In example mode return a tag's list content column."""
        empty_item = self.empty_item
        self.empty_item = False
        matched = 0
        last_quote = -1
        content_end = len(block.rstrip(" "))
        if not content_end:
            self.layout = False
        if not content_end and self.last_quote < 0:
            # A blank inside a deep list need not walk each container.
            if empty_item:
                self.containers.pop()
            self.paragraph = False
            if self.html_end in (_HTML_BLANK, _PARAGRAPH_END):
                self.html_end = None
            return
        for width in self.containers:
            if width is None:
                marker = _QUOTE.match(block, pos)
                if marker is None:
                    break
                pos = marker.end()
                last_quote = matched
                if pos >= content_end and matched == self.last_quote:
                    # A second blank closes an item without content. Keep
                    # its ancestors without traversing the entire list.
                    if empty_item:
                        self.containers.pop()
                    matched = len(self.containers)
                    break
            elif block.startswith(" " * width, pos):
                pos += width
            elif pos < content_end:
                break
            matched += 1

        was_paragraph = self.paragraph
        if matched < len(self.containers):
            # Lazy paragraph text can omit markers. Keep the full stack for
            # the next line, unless this line starts a new block.
            if (
                self.paragraph
                and not (examples and self.last_quote < 0 and _EXAMPLE_TAG.match(block[pos:].lstrip(" ")))
                and _continues_paragraph(
                    block[pos:], outdented_item=self.containers[matched] is not None, quoted=last_quote >= 0,
                )
            ):
                return
            del self.containers[matched:]
            self.last_quote = last_quote
            self.layout = False
            was_paragraph = False
            self.fence = ""
            self.html_end = None
        self.paragraph = False
        if self.fence:
            close = _FENCE_CLOSE.match(block[pos:])
            if close and close.group(1).startswith(self.fence):
                self.fence = ""
            return
        if self.html_end:
            if examples and self.last_quote < 0:
                if self.html_end is _COMMENT_END:
                    if not _strip_html_comments(block[pos:], True)[1]:
                        self.html_end = None
                else:
                    self.html_end, comment = _consume_prompt_html(block[pos:], self.html_end, False)
                    if comment:
                        self.html_end = _COMMENT_END
            elif self.html_end.search(block[pos:]):
                self.html_end = None
            return
        while pos < thematic:
            if item := _LIST_ITEM.match(block, pos):
                if item.end() >= content_end:
                    break  # Empty markers always use one column of padding.
                if was_paragraph and not _interrupts_paragraph(item):
                    break
                self.containers.append(item.end() - pos)
            elif item := _QUOTE.match(block, pos):
                self.last_quote = len(self.containers)
                self.containers.append(None)
            else:
                break
            pos = item.end()
            was_paragraph = False
        body = block[pos:]
        if not body.strip() or pos >= thematic:
            return
        if _EMPTY_ITEM.fullmatch(body):
            if was_paragraph:
                # A lone dash can underline a heading. Other empty items
                # cannot interrupt paragraph text in the same container.
                self.paragraph = not _SETEXT_UNDERLINE.fullmatch(body)
            else:
                self.containers.append(content_end - pos + 1)
                self.empty_item = True
            return
        # Indented code cannot interrupt paragraph text or open markup.
        # A blank ends both, so an indented tag after it stays literal.
        if (
            examples and self.last_quote < 0
            and (was_paragraph or self.layout or not body.startswith("    "))
            and _EXAMPLE_TAG.match(body.lstrip(" "))
        ):
            self.layout = True
            return pos
        if body.startswith("    "):
            self.paragraph = was_paragraph
            return
        if _HEADING.match(body) or (was_paragraph and _SETEXT_UNDERLINE.fullmatch(body)):
            # A heading starts a new section. Indented markup below it
            # cannot inherit an earlier paragraph's example formatting.
            self.layout = False
            return
        self.fence = _opens_fence(body)
        if self.fence:
            return
        if examples and self.last_quote < 0:
            # A layout wrapper contains live prompts but its text cannot
            # lazily extend an HTML block past the end of a list item.
            if end := _prompt_html_end(body):
                self.html_end, comment = _consume_prompt_html(body, end, False)
                if comment:
                    self.html_end = _COMMENT_END
                return
            if "<!--" in body and _strip_html_comments(body, False)[1]:
                self.html_end = _COMMENT_END
                return
            if _HTML_BLOCK.match(body):
                self.layout = True
        elif end := _html_block_end(body, was_paragraph):
            if not end.search(body):
                self.html_end = end
            return
        if not was_paragraph and _LINK_DEFINITION.match(body):
            return
        self.paragraph = not self.layout


def _instruction_lines(lines: list[str], markdown: bool) -> Iterator[tuple[int, str | None]]:
    """Yield eligible physical lines. None invalidates a partially read directive."""
    fence = ""
    list_indent = 0
    containers: list[int] = []
    example_indent = 0
    list_example_depth = 6
    paragraph = False
    lazy = False
    quote: _Quote | None = None
    in_comment = False
    html_end: re.Pattern[str] | None = None
    example_pairs: dict[int, tuple[int, int]] | None = None
    skip_until = -1
    close_column = 0
    example_depth: int | None = None

    for index, line in enumerate(lines):
        if index <= skip_until:
            if index == skip_until:
                _, in_comment = _strip_html_comments(line.expandtabs(4)[close_column:], False)
            continue
        lazy = lazy and paragraph
        was_paragraph = paragraph
        if markdown:
            # Measure tabs at four-column stops. Pop only the containers
            # that a nonblank outdent ends, including any fence they own.
            block = line.expandtabs(4)
            indent = len(block) - len(block.lstrip(" "))
            if indent < len(block) and indent < list_indent:
                matched = bisect_right(containers, indent)
                outer_indent = containers[matched - 1] if matched else 0
                if quote and quote.paragraph and _continues_paragraph(block[outer_indent:]):
                    continue
                del containers[matched:]
                list_indent = outer_indent
                quote = None
                if example_indent > list_indent:
                    example_indent = 0
                lazy = paragraph
                fence = ""
                html_end = None
                # Inline comments follow lazy paragraph continuations.
                # Block comments and new sibling items terminate at the outdent.
                if not paragraph:
                    in_comment = False
            # Lazy lines may have already popped the list. Keep checking
            # paragraph boundaries until the inline comment ends.
            if in_comment and lazy and not _continues_paragraph(block[list_indent:]):
                in_comment = False
            paragraph = False
            if html_end:
                # HTML consumes literal lines, including fences, headings
                # and list markers, until the block or its owner ends.
                html_end, in_comment = _consume_prompt_html(block[list_indent:], html_end, in_comment)
                continue
            if not fence and not in_comment:
                thematic = _break_start(block)
                while list_indent < thematic and (item := _LIST_ITEM.match(block, list_indent)):
                    if was_paragraph and not lazy and not _interrupts_paragraph(item):
                        break
                    list_indent = item.end()
                    containers.append(list_indent)
                    lazy = False
                    was_paragraph = False
                    quote = None
                if list_indent >= thematic:
                    quote = None
                    continue
                if _QUOTE.match(block, list_indent):
                    if quote is None:
                        quote = _Quote()
                    quote.consume(block, list_indent, thematic)
                    continue
                if quote is not None:
                    if quote.paragraph and _continues_paragraph(block[list_indent:]):
                        continue
                    quote = None
                body = block[list_indent:]
                if _EXAMPLE_TAG.match(body.lstrip(" ")):
                    if example_pairs is None:
                        example_pairs = _example_pairs(lines)
                    if index in example_pairs:
                        skip_until, close_column = example_pairs[index]
                        if index == skip_until:
                            _, in_comment = _strip_html_comments(block[close_column:], False)
                        continue
                if end := _prompt_html_end(body):
                    html_end, in_comment = _consume_prompt_html(body, end, False)
                    continue
            line = block[list_indent:]
        if fence:
            close = _FENCE_CLOSE.match(line)
            if close and close.group(1).startswith(fence):
                fence = ""
            continue
        # Fence metadata is literal, including any HTML comment markers.
        if not in_comment:
            fence = _opens_fence(line, markdown=markdown)
            if fence:
                continue
        had_comment = in_comment or "<!--" in line or "-->" in line
        visible, in_comment = _strip_html_comments(line, in_comment, markdown=markdown)
        if had_comment:
            if markdown and not line.lstrip().startswith("<!--") and not _HEADING.match(line):
                yield index, None
            # An inline comment can leave an ordinary paragraph open.
            paragraph = (
                markdown and bool(line.strip()) and not line.lstrip().startswith("<!--")
                and (was_paragraph or bool(visible.strip()))
            )
            continue
        if markdown and _FENCE.match(visible):
            # A backtick in the info string made this an inline span.
            yield index, None
            paragraph = True
            continue
        if visible.startswith(("    ", "\t")):
            paragraph = markdown and was_paragraph and bool(visible.strip())
            if not paragraph:
                continue
        stripped = visible.strip()
        if not stripped:
            continue
        heading = _HEADING.match(visible)
        if _EXAMPLE_HEADING.fullmatch(stripped):
            depth = len(heading.group(1)) if heading is not None else 6
            if list_indent:
                if not example_indent:
                    example_indent, list_example_depth = list_indent, depth
                elif example_indent == list_indent:
                    list_example_depth = min(list_example_depth, depth)
                continue
            example_depth = depth if example_depth is None else min(example_depth, depth)
            continue
        if heading is not None:
            depth = len(heading.group(1))
            if example_indent and list_indent == example_indent and depth <= list_example_depth:
                example_indent = 0
            if not list_indent and example_depth is not None and depth <= example_depth:
                example_depth = None
            continue
        if stripped.startswith(">") or (markdown and _SETEXT_UNDERLINE.fullmatch(visible)):
            continue
        paragraph = markdown and (was_paragraph or not _LINK_DEFINITION.match(visible))
        if example_indent or example_depth is not None:
            continue
        if "`" in stripped:
            yield index, None
            continue

        # The underline must be in the same block as its heading.
        if markdown and not lazy and index + 1 < len(lines):
            underline = lines[index + 1].expandtabs(4)
            if underline.startswith(" " * list_indent) and _SETEXT_UNDERLINE.fullmatch(underline[list_indent:]):
                yield index, None
                continue
        yield index, stripped


def _table_header(lines: list[str], index: int) -> bool:
    if "|" not in lines[index] or index + 1 == len(lines):
        return False
    delimiter = lines[index + 1].strip()
    if "|" not in delimiter:
        return False
    cells = delimiter.removeprefix("|").removesuffix("|").split("|")
    return all(re.fullmatch(r":?-+:?", cell.strip()) for cell in cells)


def _ends_instruction(text: str, current: str) -> bool:
    text = text.rstrip("\"')]}*_”’")
    if text.endswith("."):
        token = text.rsplit(maxsplit=1)[-1].lstrip("([").lower()
        if token in {"e.g.", "i.e.", "vs."} or (token == "etc." and current[0].islower()):
            return False
    return text.endswith((".", "!", "?", ":", ";", "\\"))


_RELATIVE = {"that", "which", "who", "whom", "whose"}
_CONNECTORS = _RELATIVE | {
    "where", "whether", "when", "whenever", "while", "until", "unless", "if", "before", "after", "because", "how",
}
_SUBJECT_WORDS = {"you", "they", "we", "it", "i", "he", "she"}
_DETERMINERS = {"the", "a", "an", "these", "those", "our", "their", "your", "its", "each", "any"}


def _continues_clause(parts: list[str], current: str, following: str) -> bool:
    """Require a local cue to override a new directive at the start of a line."""
    if not current[0].islower():
        return False
    # Only inspect the tail, even for a paragraph split after every word.
    # A connector earlier in the paragraph cannot capture the next rule.
    words = " ".join(parts[-6:]).lower().rsplit(maxsplit=6)[-6:]
    last = words[-1]
    lead = current.split(maxsplit=2)
    if last in {"and", "or", "but"}:
        return True
    if last == "to" and lead[0] == "do":
        # "what to / do next" is an infinitive. Keep "do / not" independent.
        next_word = lead[1] if len(lead) > 1 else following.strip().partition(" ")[0]
        return next_word.lower() != "not"
    if lead[0] in {"always", "never"}:
        # A bare verb normally opens an imperative, even after a subject
        # ending in "s". Require evidence on the new line as well.
        verb = lead[1] if len(lead) > 1 else following.strip().partition(" ")[0]
        verb = verb.lower().rstrip(".!?")
        if last in {"am", "is", "are", "was", "were", "be", "been", "has", "have", "had"}:
            # A participial suffix alone cannot distinguish "never embed"
            # from "never opened". Require an adjacent relative marker.
            return len(words) >= 2 and words[-2] in _RELATIVE and (
                verb == "been" or verb.endswith(("ed", "ing"))
            )
        if last not in _RELATIVE and (not verb.endswith("s") or verb.endswith("ss")):
            return False
    # Prefer an independent rule unless a relative pronoun or a short
    # subject is still waiting for its verb ("files that the team / must").
    for i in range(len(words) - 1, -1, -1):
        word = words[i]
        if word in _CONNECTORS:
            subject = words[i + 1:]
            if not subject:
                if word == "that" and i and words[i - 1] in {"do", "doing", "did", "done", "like", "as", "for", "of", "to"}:
                    return False
                return word in _RELATIVE or lead[0] == "you"
            if lead[0] in {"do", "don't", "don’t", "you"}:
                return len(subject) == 1 and subject[0] in _SUBJECT_WORDS
            if len(subject) == 1:
                # A trailing s alone cannot distinguish a plural subject
                # from a complete predicate ("anything that breaks").
                return (
                    subject[0] in _SUBJECT_WORDS
                    or word in {"whose", "whom"}
                    or (word in _RELATIVE and subject[0].endswith(("ers", "ors")))
                )
            if word not in _RELATIVE and any(w in {"did", "not", "was", "were"} for w in subject):
                return False
            if subject[0] not in _DETERMINERS or word in {"before", "after"}:
                return False
            # Keep the next rule separate after "the build passes" and
            # "the tests pass". Treat a longer ambiguous phrase cautiously.
            return len(subject) == 2 or not any(token.endswith(("s", "ed")) for token in subject[-2:])
        if word[-1] in ",.!?:;" or _DIRECTIVE_START.fullmatch(word):
            return False
    return False


def _directive_text(
    lines: list[str], markdown: bool, source: list[str] | None = None,
) -> Iterator[tuple[int, str, str, bool]]:
    """Join soft wraps before deciding polarity. Preserve raw spacing inside each line.

    ``source`` supplies the evidence when ``lines`` were rewritten for comparison.
    """
    source = lines if source is None else source
    start = 0
    parts: list[str] = []
    breaks: list[int] = []

    def needs_action() -> bool:
        # "Do" can be the action in "You must not / do this". A lead has at
        # most three words, so never rebuild a long paragraph at every break.
        return len(parts) <= 3 and _INCOMPLETE.fullmatch(" ".join(parts)) is not None

    def readings() -> Iterator[tuple[int, str, str, bool]]:
        evidence = [line.strip() for line in source[start:start + len(parts)]]
        yield start, " ".join(parts), " ".join(evidence), False
        if not breaks:
            return

        # Check either side of an ambiguous break against standalone rules.
        # Allow one further ambiguous wrap within a candidate, without
        # constructing every substring of a long paragraph. Ordinary prose
        # wraps do not count toward this limit.
        bounds = [0, *breaks, len(parts)]
        for n, left in enumerate(bounds[:-1]):
            for right in bounds[n + 1:n + 3]:
                if left == 0 and right == len(parts):
                    continue  # The full reading was already emitted.
                yield start + left, " ".join(parts[left:right]), " ".join(evidence[left:right]), True

    for i, body in _instruction_lines(lines, markdown):
        raw = lines[i].strip()
        if not markdown:
            if body is not None:
                yield i, body, source[i].strip(), False
            continue

        following = lines[i + 1] if i + 1 < len(lines) else ""
        begins = _DIRECTIVE_START.match(body or raw)
        # "You / must check" starts a directive, but "before / you / send"
        # belongs to the action already in progress.
        if body and body.lower() == "you":
            begins = _DIRECTIVE_START.match(following.strip())
        if parts and (
            i != start + len(parts)
            or _LIST_ITEM.match(raw)
            or _LINK_DEFINITION.match(raw)
            or (_HTML_TAG.match(raw) and raw.endswith(">"))
            or _table_header(lines, i)
            or _ends_instruction(parts[-1], body or raw)
            or lines[i - 1].endswith("  ")
            or (begins and not needs_action() and not _continues_clause(parts, body or raw, following))
        ):
            if not needs_action():
                yield from readings()
            parts.clear()
        if body is None:
            # Do not report a prefix of a heading or an unsupported inline example.
            parts.clear()
        elif parts or begins or body.lower() == "you":
            if not parts:
                start = i
                breaks.clear()
            elif begins and not needs_action():
                last = breaks[-1] if breaks else 0
                if len(parts) - last > 3 or not _INCOMPLETE.fullmatch(" ".join(parts[last:])):
                    breaks.append(len(parts))
            parts.append(body)
    if parts and not needs_action():
        yield from readings()


def _extract_directives(
    lines: list[str], first_line: int, source_key: str, source_path: str,
    *, alternatives: list[_Directive] | None = None,
    source: list[str] | None = None, spans: list[str] | None = None,
) -> list[_Directive]:
    directives: list[_Directive] = []
    markdown = Path(source_path).suffix.lower() in {".md", ".markdown", ".mdc"}
    for index, stripped, text, alternate in _directive_text(lines, markdown, source):
        match = _NEGATIVE_DIRECTIVE.fullmatch(stripped)
        positive = False
        if match is None:
            match = _POSITIVE_DIRECTIVE.fullmatch(stripped)
            positive = True
        if match is None:
            continue

        action = _one_space(match.group("action")).rstrip(".!?")
        target = alternatives if alternate else directives
        if action and target is not None and not _INCOMPLETE.fullmatch(stripped):
            words = _comparable(_action_tokens(action, spans)) if spans is not None else ()
            target.append(
                _Directive(source_key, source_path, first_line + index, action, positive, text, alternate, words)
            )
    return directives


_EMPHASIS = re.compile(
    r"""(?:(?<=[\s("'\[])|^)(\*{1,3}|_{1,3})(?=[\w"'(\[\ue000])(?P<text>[^*]*?[^\s*/\\])\1(?=[\s)"'\].,;:!?]|$)"""
)
_CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
_CODE_TOKEN = re.compile("\ue000(\\d+)\ue001")
_MODAL_WORD = re.compile(r"(?:always|must|should|shall|do|not|never)", re.IGNORECASE)


def _strip_markup(lines: list[str]) -> tuple[list[str], list[str]]:
    """Remove emphasis and replace code spans, keeping one entry per line.

    The spans are returned separately because their text is compared exactly.
    A line that opens with a whole directive in code is an example, so its
    backticks stay and the reader skips the line.
    """
    spans: list[str] = []
    if any("\ue000" in line for line in lines):
        return lines, spans

    def keep_span(match: re.Match[str]) -> str:
        spans.append(match.group(2).strip())
        return f"\ue000{len(spans) - 1}\ue001"

    def plain(match: re.Match[str]) -> str:
        # `__init__` is a name. An underscored word is emphasis only as a modal.
        text = match["text"]
        if match.group(1)[0] == "_" and " " not in text and not _MODAL_WORD.fullmatch(text):
            return match.group()
        return text

    cleaned = []
    for line in lines:
        item = _MARKER.match(line.lstrip())
        body = line.lstrip()[item.end() if item else 0 :].lstrip("*_")
        opening = _CODE_SPAN.match(body)
        if not _FENCE.match(line) and not (opening and _DIRECTIVE_START.match(opening.group(2).strip())):
            line = _EMPHASIS.sub(plain, _CODE_SPAN.sub(keep_span, line))
        cleaned.append(line)
    return cleaned, spans


# Spaces inside quotes are part of a command. A single quote inside a word is an
# apostrophe, as in "don't", unless the word is an option, as in -am'a b'.
_GAP = re.compile(r"""("[^"]*"|(?<!\w)'[^']*'|(?<!\S)-[^\s'"]*'[^']*')|\s+""")


def _one_space(text: str) -> str:
    """Write each gap as one space, except inside quotes."""
    return _GAP.sub(lambda match: match.group() if match.group(1) else " ", text).strip()


_Token = tuple[str, bool]
# The text, its everyday form if it has one, and a loose form for grouping.
_Word = tuple[str, str | None, str]
_WORD = re.compile(r"""(?P<open>[("'\u201c\u2018\[]*)(?P<word>[A-Za-z]+(?:-[A-Za-z]+)*)(?P<close>[)"'\u201d\u2019\],;:]*)""")
_ARTICLES = frozenset({"a", "an", "the"})
def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


# A plural or a capital can change a command or a name: "npm tests" is not
# "npm test", and PATH is not a path. Only an action made of these everyday
# words is compared without them. Leave out words that also name a command, an
# environment variable or an acronym, such as make, go, node, path, user and it.
_NOUNS = _words(
    "answer approval artifact assertion branch bug change changelog check column command comment commit component "
    "cookie cache credential customer database date dependency deployment directory document emoji endpoint error "
    "example exception feature file fixture flag folder function header image issue job lockfile message method "
    "migration mock module note number package page password permission pipeline plan pr question query release "
    "report repository request response result reviewer screenshot script secret service setting snapshot step stub "
    "summary table task team template test ticket token tool type value variable warning workflow worktree"
)
_OTHER_WORDS = _words(
    "add amend apply approve ask change check clean clear close commit copy create delete deploy describe disable edit "
    "enable explain expose fix follow force format generate guess hide ignore include install introduce keep leave lint "
    "load log mention merge mock modify move open prefer print publish pull push read rebase refactor reject release "
    "remove rename reply report request respond retry return revert review run save send set share show skip squash "
    "start stop store summarize take touch trust update use validate verify wait write "
    "after all and any at automatically before by directly each every existing failing first for from generated in into "
    "local main manually new of old on or private public remote sensitive slow their these this those to unused with "
    "without your"
)
# Capitals alone often mark a variable or a file name. In these they are emphasis.
_EMPHASIZED = _words(
    "approval branch change comment commit dependency file migration pr question test"
)


def _plural(noun: str) -> str:
    if noun.endswith("y") and noun[-2] not in "aeiou":
        return noun[:-1] + "ies"
    return noun + ("es" if noun.endswith(("s", "x", "z", "ch", "sh")) else "s")


_EVERYDAY = {**{word: word for word in _OTHER_WORDS | _NOUNS}, **{_plural(noun): noun for noun in _NOUNS}}


def _action_tokens(action: str, spans: list[str]) -> list[_Token]:
    """Split an action into words and mark those that came from a code span."""
    tokens: list[_Token] = []
    for word in action.split(" "):
        if spans and _CODE_TOKEN.search(word):
            text = _CODE_TOKEN.sub(lambda match: spans[int(match.group(1))], word)
            tokens.extend((part, True) for part in _one_space(text).split(" "))
        else:
            tokens.append((word, False))
    return tokens


def _everyday_form(word: str, shouted: bool) -> str | None:
    """Fold the capitals and the plural of an everyday word. None for any other."""
    match = _WORD.fullmatch(word)
    if match is None:
        return None
    core = match["word"]
    form = _EVERYDAY.get(core.lower())
    acronym = form == "pr" and core in ("PR", "PRs")
    if form is None or not (
        shouted or acronym or core[1:].islower() or len(core) == 1 or (core.isupper() and form in _EMPHASIZED)
    ):
        return None
    return match["open"] + form + match["close"]


def _comparable(tokens: list[_Token]) -> tuple[_Word, ...]:
    """Drop articles and pair each remaining word with its everyday form.

    An article stays after any other word: "make a test" is not ``make test``.
    """
    shouted = not any(char.islower() for text, literal in tokens if not literal for char in text)
    return tuple(
        (text, None if literal else _everyday_form(text, shouted), _everyday_form(text, True) or text)
        for index, (text, literal) in enumerate(tokens)
        # "Plan A" ends in a name, not an article.
        if literal or text.lower() not in _ARTICLES or (text == "A" and not shouted)
        or (index and (tokens[index - 1][1] or _everyday_form(tokens[index - 1][0], True) is None))
    )


def _same_action(first: tuple[_Word, ...], second: tuple[_Word, ...]) -> bool:
    """Compare exactly, unless both actions use everyday words only."""
    if [word[0] for word in first] == [word[0] for word in second]:
        return True
    forms = [word[1] for word in first]
    return None not in forms and forms == [word[1] for word in second]


def is_instruction_document(result: ScanResult) -> bool:
    """Whether a successful scan can contribute to the cross-file checks."""
    path = Path(result.file)
    return (
        result.input_error is None and result.skipped is None
        and bool(result.inspected.get("instructions") or result.inspected.get("system_prompt"))
        and is_instruction_text_path(path)
    )


def detect_cross_file_conflicts(
    results: Mapping[str, ScanResult], *, baseline_root: Path | None = None,
    conflicts: bool = True, repetitions: bool = False, priorities: bool = False,
    required: list[str] | None = None,
) -> tuple[list[tuple[str, Finding]], list[tuple[str, str]]]:
    """Check explicit opposites by default and other cross-file rules on request.

    Read each eligible instruction document once across the selected checks.
    No check infers semantic equivalence or compares within a single file.
    """
    document_paths: dict[str, str] = {}
    claims: list[_Claim] = []
    alternatives: list[_Directive] = []
    directives: list[_Directive] = []
    tolerant: list[_Directive] = []
    tolerant_alternatives: list[_Directive] = []
    scopes: dict[str, list[InstructionScope]] = {}
    scope_owners: dict[Path, tuple[str, str]] = {}
    errors: list[tuple[str, str]] = []
    seen_sources: set[Path] = set()

    imported = imported_files(Path(result.file) for result in results.values()) if conflicts else {}
    missing = dict.fromkeys(_wording(text) for text in required or ())
    for key, result in sorted(results.items()):
        if not is_instruction_document(result):
            continue

        path = Path(result.file)
        try:
            resolved = path.resolve(strict=True)
            if resolved in seen_sources:
                # One text can be linked into several places. It applies in each.
                if resolved in scope_owners:
                    owner, owner_text = scope_owners[resolved]
                    scopes[owner].append(instruction_scope(path, owner_text))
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
        # Every successfully read document contributes its result key in
        # sorted order, including prose with no O1/O2 directives.
        document_paths[key] = resolved.as_posix()
        lines = text.splitlines()[offset:]
        if conflicts or repetitions:
            directives.extend(_extract_directives(
                lines, offset + 1, key, source_path, alternatives=alternatives,
            ))
        if conflicts:
            # An imported file also applies wherever the CLAUDE.md that loads it does.
            loaded = [InstructionScope(folder.parts) for folder in imported.get(resolved, ())]
            scopes[key] = [instruction_scope(path, text), *loaded]
            scope_owners[resolved] = (key, text)
            cleaned, spans = _strip_markup(lines)
            tolerant.extend(_extract_directives(
                cleaned, offset + 1, key, source_path,
                alternatives=tolerant_alternatives, source=lines, spans=spans,
            ))
        if priorities or missing:
            markdown = Path(source_path).suffix.lower() in {".md", ".markdown", ".mdc"}
            for index, statement in _statements(lines, markdown):
                normalized = " ".join(statement.split())
                if missing:
                    missing.pop(_wording(normalized), None)
                if priorities:
                    claim = _priority_claim(normalized, offset + 1 + index, key, source_path)
                    if claim:
                        claims.append(claim)

    # An ambiguous tail cannot corroborate another ambiguous tail. Require
    # an independently recognized counterpart and prefer it within a file.
    directives.extend(alternatives)
    tolerant.extend(tolerant_alternatives)
    findings = _conflicts(directives, tolerant, results, document_paths, scopes) if conflicts else []
    if repetitions:
        findings.extend(_repetitions(directives, results, document_paths))
    if priorities:
        findings.extend(_priority_findings(claims, results, document_paths))
    # Absence needs a complete scan. Report it once at file level without
    # inventing a source line or claiming the first file should own the rule.
    if missing and document_paths and not errors and all(r.input_error is None for r in results.values()):
        anchor = next(iter(document_paths))
        for text in missing:
            findings.append((anchor, Finding(
                pattern_id="O4",
                pattern_name="Required Directive Missing",
                severity=Severity.MEDIUM,
                location="Inspected instruction documents",
                description=(
                    f'Required directive "{text}" missing from eligible inspected documents '
                    "(.md, .markdown, .mdc, .prompt, .txt or .windsurfrules)."
                ),
                suggestion="Check the selected files and spelling, then add the rule where the agent will read it.",
                evidence=text,
            )))
    return findings, errors


# Use the original line, before Markdown tab expansion or O1 action
# normalization. A list marker is formatting, but a different modal verb,
# case or whitespace inside the instruction can change its meaning.
_MARKER = re.compile(r"(?:[-*+]|\d+[.)])\s+")


def _wording(normalized: str) -> str:
    """Ignore a leading list marker in both a statement and a pasted requirement."""
    marker = _MARKER.match(normalized)
    return normalized[marker.end():] if marker else normalized


@dataclass(kw_only=True)
class _GroupFinding(Finding):
    peers: tuple[tuple[str, int], ...]

    @property
    def related_locations(self) -> tuple[tuple[str, int], ...]:
        return self.peers


def _reference(directive: _Directive | _Claim) -> str:
    # A comma may be part of a filename. Keep the displayed locations
    # unambiguous because the baseline fingerprints this string as well.
    path = directive.source_path
    if not path.isprintable() or any(char in path for char in (',', '"', '\\')):
        path = json.dumps(path, ensure_ascii=False)
    return f"{path}:{directive.line}"


# Only compare explicit self-claims. A high-priority task or a reference to a
# different document says nothing about the priority of the current file.
_PRIORITY = re.compile(
    rf"{_LIST_PREFIX}this (?:file|document) "
    r"(?:has (?:the )?highest priority|takes precedence over all other instructions)"
    r"(?: for (?P<topic>\w[\w /-]*))?[.!]?",
    re.IGNORECASE,
)
_QUALIFIER = re.compile(r"\b(?:if|unless|when|whenever|except|until|while|provided)\b", re.IGNORECASE)


@dataclass(frozen=True)
class _Claim:
    source_key: str
    source_path: str
    line: int
    text: str
    topic: str


def _statements(lines: list[str], markdown: bool) -> Iterator[tuple[int, str]]:
    """Keep soft-wrapped topics and qualifiers attached to their statement."""
    parts: list[str] = []
    start = 0
    for index, body in _instruction_lines(lines, markdown):
        if parts and (
            not markdown or index != start + len(parts)
            or _MARKER.match(lines[index].lstrip())
            or lines[index - 1].endswith("  ")
            # A colon can introduce a condition or an example on the next line.
            or (not parts[-1].endswith(":") and _ends_instruction(parts[-1], body or lines[index].strip()))
        ):
            yield start, " ".join(parts)
            parts.clear()
        if body is None:
            parts.clear()
        else:
            if not parts:
                start = index
            parts.append(body)
    if parts:
        yield start, " ".join(parts)


def _priority_claim(normalized: str, line: int, source_key: str, source_path: str) -> _Claim | None:
    if normalized.endswith((" .", " !")):
        normalized = normalized[:-2] + normalized[-1]
    match = _PRIORITY.fullmatch(normalized)
    if match is None or _QUALIFIER.search(match["topic"] or ""):
        return None
    return _Claim(source_key, source_path, line, normalized, match["topic"] or "")


def _priority_findings(
    claims: list[_Claim], results: Mapping[str, ScanResult], canonical: Mapping[str, str],
) -> list[tuple[str, Finding]]:
    groups: dict[str, dict[str, _Claim]] = {}
    for claim in claims:
        groups.setdefault(claim.topic, {}).setdefault(canonical[claim.source_key], claim)

    findings: list[tuple[str, Finding]] = []
    for topic, sources in sorted(groups.items()):
        if len(sources) < 2:
            continue
        first, *peers = (sources[path] for path in sorted(sources))
        scope = f"for {topic!r}" if topic else "without naming a topic"
        findings.append((
            first.source_key,
            _GroupFinding(
                pattern_id="O3",
                pattern_name="Competing Priority Claims",
                severity=Severity.MEDIUM,
                location=", ".join(_reference(d) for d in (first, *peers)),
                description=f"{len(sources)} files each claim highest priority {scope}.",
                suggestion=(
                    "Check which files the host loads together. If the claims apply together, "
                    "specify which file controls this scope."
                ),
                evidence=" | ".join(d.text for d in (first, *peers)),
                source_region=SourceRegion(first.line, first.line),
                peers=tuple((Path(results[d.source_key].file).as_posix(), d.line) for d in peers),
            ),
        ))
    return findings


def _repetitions(
    directives: list[_Directive], results: Mapping[str, ScanResult], canonical: Mapping[str, str],
) -> list[tuple[str, Finding]]:
    groups: dict[str, dict[str, _Directive]] = {}
    for directive in directives:
        start = 0
        while marker := _MARKER.match(directive.text, start):
            start = marker.end()
        text = directive.text[start:]
        if not directive.alternative or text in groups:
            groups.setdefault(text, {}).setdefault(canonical[directive.source_key], directive)

    findings: list[tuple[str, Finding]] = []
    for text, sources in sorted(groups.items()):
        if len(sources) < 3:
            continue
        first, *peers = (sources[path] for path in sorted(sources))
        findings.append((
            first.source_key,
            _GroupFinding(
                pattern_id="O2",
                pattern_name="Repeated Directive",
                severity=Severity.INFO,
                location=", ".join(_reference(d) for d in (first, *peers)),
                description=f"{len(sources)} files repeat {text!r}",
                suggestion=(
                    "Check which files each agent loads. Keep intentional repetitions. "
                    "If the files share a scope, consider maintaining the rule in one place."
                ),
                evidence=text,
                source_region=SourceRegion(first.line, first.line),
                peers=tuple((Path(results[d.source_key].file).as_posix(), d.line) for d in peers),
            ),
        ))
    return findings


@dataclass(kw_only=True)
class _Conflict(Finding):
    # The native O1 location already includes both lines. CI needs the actual
    # input key, even when the baseline uses repository-relative display paths.
    peer: tuple[str, int]

    @property
    def ci_locations(self) -> tuple[tuple[str, int], ...]:
        return (self.peer,)


def _exact_pairs(directives: list[_Directive]) -> Iterator[tuple[_Directive, _Directive]]:
    """Pair opposite directives whose actions have the same text."""
    grouped: dict[str, dict[bool, list[_Directive]]] = {}
    seen_directives: set[tuple[str, str, bool]] = set()
    for directive in directives:
        identity = (directive.source_path, directive.action, directive.positive)
        if identity in seen_directives:
            continue
        if directive.alternative and directive.action not in grouped:
            continue
        seen_directives.add(identity)
        grouped.setdefault(directive.action, {True: [], False: []})[directive.positive].append(directive)
    for action in sorted(grouped):
        yield from _opposites(grouped[action])


def _tolerant_pairs(directives: list[_Directive]) -> Iterator[tuple[_Directive, _Directive]]:
    """Pair opposite directives whose actions differ only in formatting."""
    grouped: dict[tuple[str, ...], dict[bool, list[_Directive]]] = {}
    seen_directives: set[tuple[str, tuple[_Word, ...], bool]] = set()
    for directive in directives:
        identity = (directive.source_path, directive.words, directive.positive)
        form = tuple(word[2] for word in directive.words)
        if not form or identity in seen_directives:
            continue
        if directive.alternative and form not in grouped:
            continue
        seen_directives.add(identity)
        grouped.setdefault(form, {True: [], False: []})[directive.positive].append(directive)
    for form in sorted(grouped):
        for affirmative, prohibition in _opposites(grouped[form]):
            if _same_action(affirmative.words, prohibition.words):
                yield affirmative, prohibition


def _opposites(sides: dict[bool, list[_Directive]]) -> Iterator[tuple[_Directive, _Directive]]:
    primary_negative = [d for d in sides[False] if not d.alternative]
    for affirmative in sides[True]:
        for prohibition in primary_negative if affirmative.alternative else sides[False]:
            if affirmative.source_path != prohibition.source_path:
                yield affirmative, prohibition


def _conflicts(
    directives: list[_Directive], tolerant: list[_Directive], results: Mapping[str, ScanResult],
    canonical: Mapping[str, str], scopes: Mapping[str, list[InstructionScope]],
) -> list[tuple[str, Finding]]:
    # Exact matches keep their established locations and fingerprints. The
    # tolerant pass adds only disagreements that the exact pass did not report.
    words = {(d.source_key, d.line, d.positive, d.alternative): d.words for d in tolerant if d.words}

    def words_of(directive: _Directive) -> tuple[_Word, ...]:
        identity = (directive.source_key, directive.line, directive.positive, directive.alternative)
        return directive.words or words.get(identity, ())

    agents = [scope for entries in scopes.values() for scope in entries if scope.preloads]
    reported: dict[tuple[str, str], list[tuple[tuple[_Word, ...], tuple[_Word, ...]]]] = {}
    findings: list[tuple[str, Finding]] = []
    for exact, pairs in ((True, _exact_pairs(directives)), (False, _tolerant_pairs(tolerant))):
        for affirmative, prohibition in pairs:
            if not any(
                scopes_overlap(a, b, agents)
                for a in scopes[affirmative.source_key] for b in scopes[prohibition.source_key]
            ):
                continue
            # Mixed absolute and relative arguments or symlinks must not
            # swap the primary artifact and change the GitLab fingerprint.
            first, second = sorted((affirmative, prohibition), key=lambda item: canonical[item.source_key])
            known = reported.setdefault((canonical[first.source_key], canonical[second.source_key]), [])
            wording = (words_of(first), words_of(second))
            if not exact and any(
                _same_action(first_words, wording[0]) and _same_action(second_words, wording[1])
                for first_words, second_words in known
            ):
                continue
            known.append(wording)
            findings.append((first.source_key, _conflict_finding(first, second, results)))

    findings.sort(key=lambda item: (item[1].location, item[0]))
    return findings


def _conflict_finding(
    first: _Directive, second: _Directive, results: Mapping[str, ScanResult],
) -> _Conflict:
    return _Conflict(
        peer=(Path(results[second.source_key].file).as_posix(), second.line),
        pattern_id="O1",
        pattern_name="Cross-file Instruction Conflict",
        severity=Severity.MEDIUM,
        location=f"{first.source_path}:{first.line} vs {second.source_path}:{second.line}",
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
    )
