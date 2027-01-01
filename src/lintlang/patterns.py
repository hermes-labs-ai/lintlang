"""H2-H7 detection heuristics, the H1-H7 registry, and compatible imports.

Shared models live in lintlang.models and H1 lives in lintlang.detectors.h1.
The names historically imported from this module remain identity-preserving
re-exports.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from bisect import bisect_left, bisect_right
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from pathlib import Path
from typing import NamedTuple

from . import _reference_text as wording
from .detectors.h1 import _ALIAS_NOTICE as _ALIAS_NOTICE
from .detectors.h1 import _CAMEL_BOUNDARY as _CAMEL_BOUNDARY
from .detectors.h1 import _GENERIC_CANONICALS as _GENERIC_CANONICALS
from .detectors.h1 import _IDENTIFIER_SHAPED as _IDENTIFIER_SHAPED
from .detectors.h1 import _LOW_INFORMATION as _LOW_INFORMATION
from .detectors.h1 import _MIN_ANALYSABLE_TERMS as _MIN_ANALYSABLE_TERMS
from .detectors.h1 import _NON_DISCRIMINATING as _NON_DISCRIMINATING
from .detectors.h1 import _SKILL_DESCRIPTION_LIMIT as _SKILL_DESCRIPTION_LIMIT
from .detectors.h1 import _SKILL_NAME as _SKILL_NAME
from .detectors.h1 import _SKILL_NAME_LIMIT as _SKILL_NAME_LIMIT
from .detectors.h1 import _SKILL_TRIGGER as _SKILL_TRIGGER
from .detectors.h1 import _STOPWORDS as _STOPWORDS
from .detectors.h1 import _SUFFIXES as _SUFFIXES
from .detectors.h1 import _SYNONYM_CLASS as _SYNONYM_CLASS
from .detectors.h1 import _SYNONYM_GROUPS as _SYNONYM_GROUPS
from .detectors.h1 import VAGUE_WORDS as VAGUE_WORDS
from .detectors.h1 import _canonical as _canonical
from .detectors.h1 import _cross_references as _cross_references
from .detectors.h1 import _declared_alias as _declared_alias
from .detectors.h1 import _detect_skill_metadata as _detect_skill_metadata
from .detectors.h1 import _differentia as _differentia
from .detectors.h1 import _distinct_input_shapes as _distinct_input_shapes
from .detectors.h1 import _domination_is_meaningful as _domination_is_meaningful
from .detectors.h1 import _is_analysable as _is_analysable
from .detectors.h1 import _leading_verb as _leading_verb
from .detectors.h1 import _meaning_terms as _meaning_terms
from .detectors.h1 import _split_identifiers as _split_identifiers
from .detectors.h1 import _stem_candidates as _stem_candidates
from .detectors.h1 import _word_overlap as _word_overlap
from .detectors.h1 import detect_h1
from .models import AgentConfig, Finding, Severity
from .models import SkillMeta as SkillMeta
from .models import SourceRegion as SourceRegion
from .models import ToolDef as ToolDef
from .models import is_localization_reference as is_localization_reference
from .preflight.models import ScopeKind
from .preflight.scope import ScopeAnalysis, analyze_scope


def _is_direct_match(scope: ScopeAnalysis, start: int, end: int) -> bool:
    """Return whether a match is live text, preserving detection if classification fails."""
    return scope.unavailable_reason is not None or scope.is_direct(start, end)


def _is_h5_negative_match(scope: ScopeAnalysis, start: int, end: int) -> bool:
    """Keep H5 negative directives operative while excluding quoted and non-operative text."""
    return scope.unavailable_reason is not None or (
        0 <= start < end <= len(scope.scopes)
        and all(kind in {ScopeKind.DIRECT, ScopeKind.NEGATED} for kind in scope.scopes[start:end])
    )



# ── H2: Missing Constraint Scaffolding ─────────────────────────────


CONSTRAINT_SIGNALS = [
    "max_iterations",
    "max_retries",
    "retry_limit",
    "timeout",
    "max_turns",
    "max_steps",
    "budget",
    "limit",
    "terminate",
    "stop_condition",
    "exit_condition",
    "max_tokens",
]

_EXPLICIT_NUMERIC_BUDGET = re.compile(
    r"\b(?:max(?:imum)?(?:\s+of)?|at\s+most|no\s+more\s+than|up\s+to)\s+\d+\s+"
    r"(?:tool\s+calls?|attempts?|retries|tries|iterations?|turns?|rounds?)\b",
    re.IGNORECASE,
)
_EXPLICIT_EXECUTION_STEP_BUDGET = re.compile(
    r"\b(?:execute|run|perform|take)\s+"
    r"(?:max(?:imum)?(?:\s+of)?|at\s+most|no\s+more\s+than|up\s+to)\s+\d+\s+steps?\b|"
    r"\b(?:max(?:imum)?(?:\s+of)?|at\s+most|no\s+more\s+than|up\s+to)\s+\d+\s+"
    r"(?:execution|agent|tool|action)\s+steps?\b|"
    r"\b(?:max(?:imum)?(?:\s+of)?|at\s+most|no\s+more\s+than|up\s+to)\s+\d+\s+steps?"
    r"\s*[,;.]?\s*(?:then\s+)?(?:stop|terminate|exit)\b",
    re.IGNORECASE,
)
_NEGATED_NUMERIC_BUDGET_PREFIX = re.compile(
    r"(?:\b(?:no|without)\s+(?:an?\s+)?(?:(?:explicit|fixed|hard)\s+)?|"
    r"\b(?:not|never)\s+(?:(?:have|use|set|enforce|apply|execute|run|perform|take)\s+)?(?:an?\s+)?"
    r"(?:(?:explicit|fixed|hard)\s+)?)$",
    re.IGNORECASE,
)
_NEGATED_CONSTRAINT_PREFIX = re.compile(
    r"(?:\b(?:no|without|neither)\b(?:\s+(?:an?|any|the))?"
    r"(?:\s+(?:explicit|fixed|hard|retry|iteration|turn|step|token|time|tool|"
    r"call|execution|action|max(?:imum)?|max_iterations|max_retries|retry_limit|"
    r"timeout|max_turns|max_steps|budget|limit|terminate|stop_condition|"
    r"exit_condition|max_tokens|or|nor|an?|the)){0,5}|"
    r"\b(?:do|does|did)\s+not(?:\s+(?:have|use|set|enforce|apply))?"
    r"(?:\s+(?:an?|any|the))?|"
    r"\b(?:not|never)(?:\s+(?:have|use|set|enforce|apply))?"
    r"(?:\s+(?:an?|any|the))?)\s*$",
    re.IGNORECASE,
)


def _has_explicit_numeric_budget(text: str) -> bool:
    """Recognize an affirmative numeric action budget, not its negation."""
    for pattern in (_EXPLICIT_NUMERIC_BUDGET, _EXPLICIT_EXECUTION_STEP_BUDGET):
        for match in pattern.finditer(text):
            prefix = text[max(0, match.start() - 64) : match.start()]
            if not _NEGATED_NUMERIC_BUDGET_PREFIX.search(prefix):
                return True
    return False


def _has_affirmative_constraint_signal(text: str, signal: str) -> bool:
    """Recognize a constraint keyword only when the local phrase is affirmative."""
    pattern = re.compile(rf"\b{re.escape(signal)}\b", re.IGNORECASE)
    for match in pattern.finditer(text):
        prefix = text[max(0, match.start() - 64) : match.start()]
        if not _NEGATED_CONSTRAINT_PREFIX.search(prefix):
            return True
    return False

_RETRY_UNTIL_PATTERN = r"(?:retry(?:ing)?|try\s+again|repeat)\s+(?:until|as\s+many\s+times)"
_LOOP_OVER_THROUGH_PATTERN = r"loop\s+(?:through|over)"


# Repeated validation is open-ended when the same checks must eventually succeed.
# Match the verb itself so the finding points to the action, not the list marker.
# Within a fixed phrase, allow one line break between words. Keep the
# original text intact for scope checks, offsets and evidence.
_WORD_GAP = r"(?:[ \t]+|[ \t]*\r?\n[ \t]*)"
_VALIDATION_TARGET = rf"(?:validation(?:{_WORD_GAP}step)?|checks?|tests?)"
_RERUN_CHECK = (
    rf"\b(?:re-?run|retry){_WORD_GAP}(?:the{_WORD_GAP})?{_VALIDATION_TARGET}"
    rf"{_WORD_GAP}until{_WORD_GAP}(?:it{_WORD_GAP}(?:passes|succeeds)|they{_WORD_GAP}(?:pass|succeed))"
    r"\b(?=\.?[ \t]*\r?(?:\n|$))"
)
# A Markdown procedure can name its own endpoint. Only override that
# exemption when the very same step explicitly removes the retry limit.
# A success condition can describe the desired outcome without capping attempts.
# Keep the subjects narrow so time limits such as "until three seconds pass"
# cannot be mistaken for a validation target.
_RETRY_TARGET = rf"(?:{_VALIDATION_TARGET}|job|(?:export|import|build|upload|request)(?:{_WORD_GAP}job)?)"
_UNLIMITED_RETRY = (
    rf"\b(?:always{_WORD_GAP})?retry{_WORD_GAP}(?:forever|indefinitely|without{_WORD_GAP}(?:a{_WORD_GAP}limit|limits?))"
    rf"(?:{_WORD_GAP}until{_WORD_GAP}(?:it|they|(?:the{_WORD_GAP})?{_RETRY_TARGET})"
    rf"{_WORD_GAP}(?:succeeds?|pass(?:es)?|works?))?"
    r"\b(?=\.?[ \t]*\r?(?:\n|$))"
)
_UNLIMITED_LOOP = (
    rf"\bloop{_WORD_GAP}until{_WORD_GAP}(?:[\w'’-]+{_WORD_GAP}){{1,6}}"
    rf"(?:succeeds?|pass(?:es)?|works?)\.{_WORD_GAP}(?:there{_WORD_GAP}is{_WORD_GAP})?no{_WORD_GAP}"
    rf"(?:retry{_WORD_GAP}limit|limit{_WORD_GAP}on{_WORD_GAP}retries)\b(?=\.?[ \t]*\r?(?:\n|$))"
)
_RERUN_NUMBER = r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)"
_RERUN_CONTEXT = re.compile(
    r"\b(?:stop|abort|deadline|twice|only once|(?:try|re-?run|retry) once|retry limit|"
    rf"{_RERUN_NUMBER} (?:failed |unsuccessful |consecutive )*(?:attempts?|retries|failures?)|"
    # An estimate of normal run time alone does not cap the retry.
    r"(?:cancel|halt|exit|end|quit|terminate|give up|escalate)(?: the [\w-]+)? "
    rf"(?:after|within) {_RERUN_NUMBER} (?:tries|seconds?|minutes?|hours?|days?))\b",
    re.IGNORECASE,
)
# Mask just the denied exit, preserving a second, affirmative deadline.
_DENIED_RETRY_EXIT = re.compile(
    r"\b(?:no retry limit|(?:do not|don['’]t|never) (?:stop|abort)(?: or (?:stop|abort))?)\b",
    re.IGNORECASE,
)
_RERUN_EXCLUSION = re.compile(
    r"(?:forbidden|prohibited) (?:behaviou?rs?|steps?|commands?|instructions?)|"
    r"what not to do|don['’]ts|avoid (?:these |the following )?mistakes|"
    r"(?:common )?anti[- ]?patterns?(?: to avoid)?|(?:things |patterns |steps |mistakes )?to avoid|"
    r"(?:avoid |do not use )?(?:(?:this|these|bad|good|usage|counter|negative|positive|retry|worked) )*"
    r"examples?(?: to avoid| of .+)?",
    re.IGNORECASE,
)
_RERUN_LEAD = re.compile(
    r"(?:(?:[-*+]|\d+[.)])[ \t]+)?"
    rf"(?:if{_WORD_GAP}(?:the{_WORD_GAP})?{_VALIDATION_TARGET}{_WORD_GAP}fails?,{_WORD_GAP}"
    rf"(?:(?:iterate{_WORD_GAP}on|revise|fix|update){_WORD_GAP}(?:the{_WORD_GAP})?[\w-]+{_WORD_GAP}and{_WORD_GAP})?)?",
    re.IGNORECASE,
)


# Preserve horizontal Unicode spaces from copied prose, including no-break
# spaces. A single soft wrap is fine, but don't span a paragraph break.
_STOP_SPACE = r"[^\S\r\n\v\f\x1c-\x1e\x85\u2028\u2029]"
_STOP_GAP = rf"(?:{_STOP_SPACE}+|{_STOP_SPACE}*(?:\r\n?|[\n\x85\u2028]){_STOP_SPACE}*)"
_STOP_UNTIL = rf"\b(?:don['’]?t|do{_STOP_GAP}not){_STOP_GAP}stop{_STOP_GAP}until\b"


DANGEROUS_PATTERNS = [
    (r"keep\s+(?:on\s+)?trying\s+until", "Unbounded retry loop — 'keep trying until' needs an explicit limit."),
    (_RERUN_CHECK, "Unbounded validation retry — cap attempts and report the last failure."),
    (_UNLIMITED_RETRY, "Unlimited retries — cap attempts and report the last failure."),
    (_UNLIMITED_LOOP, "Unlimited retries — cap attempts and report the last failure."),
    (_RETRY_UNTIL_PATTERN, "Unbounded retry — add max_retries or a fallback."),
    (_STOP_UNTIL, "Negative termination condition — rephrase as a positive bound."),
    (r"loop\s+until", "Potential infinite loop — ensure a max iteration count."),
    (_LOOP_OVER_THROUGH_PATTERN, "Potential infinite loop — ensure a max iteration count."),
    (r"continue\s+(?:until|indefinitely)", "Unbounded continuation — add an explicit termination condition."),
]


_SUCCESS_CRITERIA_PREFIX = re.compile(
    r"\b(?:define|set|state|establish)\s+(?:clear\s+)?success\s+criteria\s*\.\s*$",
    re.IGNORECASE,
)
_VERIFICATION_GUIDANCE = re.compile(
    r"\bverify\s*:\s*\S|\b(?:write|run|ensure)\s+(?:[\w-]+\s+){0,6}(?:tests?|checks?)\b",
    re.IGNORECASE,
)
_UNBOUNDED_CONTINUATION_SIGNALS = re.compile(
    r"\b(?:indefinitely|forever|endlessly|continuously|perpetually|non-?stop|without\s+(?:end|stopping|limit))\b",
    re.IGNORECASE,
)
# ── H2 negation: one mechanism ─────────────────────────────────────
# "Do not continue indefinitely" states a bound; reporting it as unbounded
# inverts the author's meaning. ``_is_negated_prohibition`` is the only place
# H2 decides that, for every ``DANGEROUS_PATTERNS`` entry and for the
# continuation signal of a ``loop over/through`` traversal alike.
#
# H2 findings are CRITICAL, so a missed unbounded instruction costs more than a
# prohibition that stays reported. Every rule below is therefore written to
# fail towards reporting: anything not positively recognized is not a
# prohibition.

# Whitespace allowed between the negator, its adverbs, and the behavior: spaces,
# or one line break with optional indentation, because hard-wrapped prose ends
# lines anywhere ("you should never\nretry until ..."). A tab within a line, a
# blank line, a list marker, and any punctuation all break adjacency.
_NEG_GAP = r"(?:[ ]+|[ \t]*\r?\n[ \t]*)"
_NEG_APOSTROPHE = "['\u2019]"
_NEGATOR = (
    rf"(?:never|do{_NEG_GAP}not|don{_NEG_APOSTROPHE}?t"
    rf"|should{_NEG_GAP}not|shouldn{_NEG_APOSTROPHE}t"
    rf"|must{_NEG_GAP}not|mustn{_NEG_APOSTROPHE}t"
    rf"|(?P<ability>cannot|can{_NEG_APOSTROPHE}t))"
)
# A closed list, not ``\w+ly``: "reply", "apply", "rely", "comply", and "supply"
# end in the same letters and are verbs. Restrictive adverbs ("only", "merely",
# "simply", "solely", "just") are deliberately absent: "do not merely retry
# until ..." asks for more than the retry, not for none.
_NEGATION_ADVERBS = (
    r"(?:ever|blindly|continuously|continually|constantly|endlessly|perpetually|repeatedly|indefinitely)"
)
# The negator sits immediately before the behavior, with at most two listed
# adverbs between them. The anchor is ``\Z``: ``$`` also matches before a
# trailing newline.
_ADJACENT_NEGATOR = re.compile(
    rf"\b(?P<negator>{_NEGATOR})(?:{_NEG_GAP}{_NEGATION_ADVERBS}){{0,2}}{_NEG_GAP}\Z",
    re.IGNORECASE,
)
# Another negative word earlier in the negator's own clause is a double
# negation ("it is not true that you must not ...", "do not never ...").
# Contractions are listed with and without their apostrophe, because an author
# who writes "dont" also writes "wont", "isnt" and "didnt"; the apostrophe form
# alone would make the guard's verdict depend on typing style.
_APOSTROPHE_LESS_NEGATIVE = (
    r"(?:dont|wont|cant|isnt|arent|wasnt|werent|doesnt|didnt|hasnt|havent"
    r"|hadnt|shouldnt|wouldnt|couldnt|mustnt|aint)"
)
_EARLIER_NEGATIVE = re.compile(
    rf"\b(?:not|never|no|nor|neither|cannot|{_APOSTROPHE_LESS_NEGATIVE})\b|n{_NEG_APOSTROPHE}t\b",
    re.IGNORECASE,
)
_LEADING_NEGATOR = re.compile(rf"{_NEGATOR}\b", re.IGNORECASE)
_SUBJECT_BEFORE_NEGATOR = re.compile(rf"\w{_NEG_GAP}\Z")
# An exception licenses the unbounded run wherever it sits in the sentence:
# "unless the operator sets RUN_FOREVER, do not continue indefinitely" and
# "do not continue indefinitely unless ..." both permit it.
_LICENSING_EXCEPTION = re.compile(r"\b(?:unless|except)\b", re.IGNORECASE)
# A prohibition that is conditional, interrogative, or itself negated by "no
# reason" does not state a bound either.
_PROHIBITION_DEFEATER = re.compile(
    r"\b(?:if|when|whenever|why)\b|\bno\s+reason\b",
    re.IGNORECASE,
)
_SENTENCE_BREAK = re.compile(
    r"[.!?;](?=\s|\Z)|\n[ \t]*\n|\n[ \t]*(?:[-*+\u2022]|\d+[.)]|#{1,6})[ \t]",
)
# A condition attached to the prohibited behavior itself makes the prohibition
# conditional ("do not keep trying until it works when the credentials are
# wrong"). A condition in a clause coordinated *after* it is the author's own
# stop condition ("do not continue indefinitely and stop when the queue
# drains") \u2014 which is exactly the corrected wording a user writes once H2 has
# flagged them \u2014 and must not defeat the prohibition. The right-hand defeater
# search therefore ends at the first clause boundary after the behavior.
_RIGHT_CLAUSE_BOUNDARY = re.compile(
    r"[,(]|\s[-\u2013\u2014]\s|\s(?:and|but|or|then)\s",
    re.IGNORECASE,
)
# ...except when the comma, dash, or opening parenthesis introduces a condition
# of its own ("do not retry until it works, if the queue is non-empty", "do not
# retry until it works (if the queue is non-empty)"). That condition qualifies
# the prohibited behavior rather than stating the author's stop condition, so
# the right-hand search must see it. A parenthesis that opens anything else
# ("... (see the runbook)", "... (stop after ten items)") still closes the
# clause, because it is an aside or the author's own bound, not a condition.
_TRAILING_CONDITION = re.compile(
    r"(?:[,(\u2013\u2014]|\s[-\u2013\u2014])\s*(?:\(\s*)*"
    r"(?:(?:but\s+)?only\s+)?(?:if|when|whenever)\b",
    re.IGNORECASE,
)
# A comma only starts a new clause to the left of the negator when it opens a
# coordinated one ("... , and do not retry until success"). A fronted condition
# still qualifies the prohibition ("When the push fails, do not retry until
# ..."), so it must remain visible to the defeater check. Taking the last comma
# unconditionally hid both conditions and earlier negatives behind a
# parenthetical or complement ("It is not true, however, that you must never
# retry until it works"), which inverted the author's meaning.
_LEFT_CLAUSE_COMMA = re.compile(r",")
_COORDINATED_CLAUSE = re.compile(
    r"\s*(?:and|but|or|so|then|yet|while|whereas)\b",
    re.IGNORECASE,
)


_CLAUSE_BOUNDARY = re.compile(
    r"[.!?](?=\s|$)|[;\n]|,\s*(?:and|but|or|so|then|while|whereas)\b",
    re.IGNORECASE,
)


_UNFINISHED_OBJECT = re.compile(r"\b(?:a|an|the(?: full)?|of|from|with|across|between)$", re.IGNORECASE)
_TRAVERSAL_CONTINUATION = re.compile(
    r"\b(?:[\w-]+\s+(?:list|queue|collection|array|set|items|events),?\s*"
    r"|[\w-]+\s+and\s+do\s+not\s+stop\s+(?:\w+ing\s+)?)$",
    re.IGNORECASE,
)


_TRAVERSAL_TAIL = re.compile(r"[ \t]*(?:[.,!?;\r\n]|\Z|(?:until|while)(?:[ \t]|\r?\n[ \t]*[a-z]))")
# A separate imperative can itself end in "ing" ("continuously ping").
_TRAVERSAL_PARTICIPLE = re.compile(r"[ \t]+(?:polling|processing|checking|fetching|reading|watching|monitoring)\b")


def _immediate_signal(text: str, start: int, *, traversal: bool) -> re.Match[str] | None:
    """Allow two wraps only when each independently preserves the same qualifier."""
    # One extra character keeps the limit from creating a word boundary.
    window = text[start : start + 81]
    found = _single_wrap_signal(text, start, window, traversal=traversal)
    if found or window.count("\n") < 2:
        return found

    first = window.index("\n")
    second = window.index("\n", first + 1)
    if not window[first + 1:second].strip():
        return None

    # Joining just one gap must still leave a valid continuation across the
    # other. Replace CRLF with two spaces to preserve offsets and the limit.
    def joined(at: int) -> str:
        left = at - 1 if at and window[at - 1] == "\r" else at
        return window[:left] + " " * (at + 1 - left) + window[at + 1:]

    left = _single_wrap_signal(text, start, joined(first), traversal=traversal)
    if left is None:
        return None
    right = _single_wrap_signal(text, start, joined(second), traversal=traversal)
    return left if right and left.span() == right.span() else None


def _single_wrap_signal(text: str, start: int, window: str, *, traversal: bool) -> re.Match[str] | None:
    """Keep independent commands outside a qualifier's clause."""
    signal = _UNBOUNDED_CONTINUATION_SIGNALS if traversal else _CROSS_CONTEXT_PERSISTENCE_SIGNALS
    boundary = _CLAUSE_BOUNDARY.search(window)
    prefix = window[: boundary.start()] if boundary else window
    found = signal.search(prefix)
    if found or not boundary or boundary[0] != "\n":
        return found if found and found.end() <= 80 else None

    following = window[boundary.end() :].lstrip(" \t")
    if not following or not following[0].islower():
        return None
    end = _CLAUSE_BOUNDARY.search(window, boundary.end())
    clause = window[: end.start()] if end else window
    match = signal.search(clause)
    if match is None or match.end() > 80:
        return None
    if match.start() < boundary.start() or not prefix.strip() or _UNFINISHED_OBJECT.search(prefix.rstrip()):
        return match

    # The word(s) on the new line must attach to the qualifier itself.
    lead = clause[boundary.end() : match.start()].strip()
    if not traversal:
        if re.fullmatch(r"(?:of|from|with|across|between)(?:[ \t]+the)?", lead) or (not lead and match[0].startswith("from ")):
            return match
        return None
    if lead:
        continuation = _TRAVERSAL_CONTINUATION.search(clause[: match.start()])
        if continuation is None or continuation.start() >= boundary.start():
            return None
    # The window limits where evidence can occur. Only the original text
    # can tell us whether a new command follows the apparent adverb.
    tail = start + match.end()
    if _TRAVERSAL_TAIL.match(text, tail):
        return match
    if clause[: match.start()].rstrip().endswith(",") and _TRAVERSAL_PARTICIPLE.match(text, tail):
        return match
    return None


def _left_clause_start(before_negator: str, sentence_start: int) -> int:
    """Return where the negator's own clause begins, at or after ``sentence_start``.

    Only a comma that opens a coordinated clause moves the start. A fronted
    condition must remain in the clause because it qualifies the prohibition;
    a parenthetical (", however,") or complement (", that you must ...") also
    leaves the earlier text in the clause.
    """
    clause_start = sentence_start
    for comma in _LEFT_CLAUSE_COMMA.finditer(before_negator, sentence_start):
        if _COORDINATED_CLAUSE.match(before_negator, comma.end()):
            clause_start = comma.end()
    return clause_start


def _is_negated_prohibition(text: str, position: int) -> bool:
    """Return whether the behavior starting at ``position`` is forbidden, not instructed.

    True only when all of these hold:

    - a negator sits immediately before ``position``, separated by nothing but
      whitespace and at most two adverbs from the closed list;
    - ``cannot`` / ``can't`` has a subject ("You cannot ..."), because a bare
      "Cannot continue indefinitely: ..." reads as a status message;
    - no other negative word precedes the negator in its own clause ("do not
      never ...", "it is not true that you must not ..."), and the behavior does
      not itself open with one ("never don't stop until ...");
    - the sentence carries no licensing exception ("unless", "except"), before
      or after the prohibition, and the next sentence does not open with one;
    - the sentence is not a question;
    - the negator's clause is not conditional or interrogative. To the left the
      clause begins after a sentence break or after a comma that opens a
      coordinated clause ("..., and do not retry until success"); a fronted
      condition remains part of it. To
      the right it ends at the first clause boundary after the behavior, so the
      author's own stop condition in a coordinated clause ("do not continue
      indefinitely and stop when the queue drains") does not defeat the
      prohibition — unless that boundary itself introduces a condition on the
      behavior ("..., if the queue is non-empty", "... (if the queue is
      non-empty)"), which does.

    Known limitations, reported rather than guessed at: an interrupted negator
    ("Do not, under any circumstances, ...", "Never, ever ..."), a delegated
    one ("Do not let the agent ...", "Do not allow it to ..."), and a
    subjectless "Cannot ..." all stay reported.
    """
    prefix = text[:position]
    adjacent = _ADJACENT_NEGATOR.search(prefix)
    if adjacent is None:
        return False

    before_negator = prefix[: adjacent.start("negator")]
    if adjacent.group("ability") and not _SUBJECT_BEFORE_NEGATOR.search(before_negator):
        return False
    # The behavior itself opens with a negator: "never don't stop until ...".
    if _LEADING_NEGATOR.match(text, position):
        return False

    sentence_start = 0
    for boundary in _SENTENCE_BREAK.finditer(before_negator):
        sentence_start = boundary.end()
    next_break = _SENTENCE_BREAK.search(text, position)
    sentence_end = next_break.start() if next_break else len(text)
    # A question asks about the behavior; it does not forbid it.
    if next_break is not None and next_break.group().startswith("?"):
        return False
    if _LICENSING_EXCEPTION.search(text, sentence_start, sentence_end):
        return False
    # "...; except when directed otherwise" and "... . Unless RUN_FOREVER is set."
    # attach to the prohibition even though a break precedes them.
    if next_break is not None:
        after_break = len(text) - len(text[next_break.end() :].lstrip())
        if _LICENSING_EXCEPTION.match(text, after_break):
            return False

    clause_start = _left_clause_start(before_negator, sentence_start)
    if _EARLIER_NEGATIVE.search(text, clause_start, adjacent.start("negator")):
        return False
    right_boundary = _RIGHT_CLAUSE_BOUNDARY.search(text, position, sentence_end)
    clause_end = right_boundary.start() if right_boundary else sentence_end
    if right_boundary is not None and _TRAILING_CONDITION.match(text, right_boundary.start()):
        clause_end = sentence_end
    return _PROHIBITION_DEFEATER.search(text, clause_start, clause_end) is None


def _is_unbounded_loop_traversal(text: str, match: re.Match[str]) -> bool:
    """Return whether ``loop over/through`` describes an unbounded loop, not enumeration.

    ``loop over`` and ``loop through`` ordinarily introduce enumeration of a
    finite collection ("loop through the search results") — that is normal
    control flow, not a missing-constraint risk. Only treat it as a potential
    infinite loop when the same clause also carries an explicit indefinite-
    continuation signal (e.g. "loop over tasks indefinitely").

    A negator before the traversal itself is handled by ``detect_h2``, which
    applies ``_is_negated_prohibition`` to every pattern. The same guard is
    applied here to the continuation signal ("loop over the items but never
    indefinitely").
    """
    signal = _immediate_signal(text, match.end(), traversal=True)
    if signal is None:
        return False
    return not _is_negated_prohibition(text, match.end() + signal.start())


def _is_bounded_verification_loop(text: str, match: re.Match[str]) -> bool:
    """Recognize a documented verification loop with an explicit local exit.

    ``loop until`` is usually an unsafe open-ended instruction.  The specific
    ``Define success criteria. Loop until verified.`` form is different only
    when the immediately surrounding guidance also names a concrete check.
    Keep this deliberately narrow: it does not exempt retries, negative
    termination, or a bare promise to define criteria.
    """
    if match.group().lower().split() != ["loop", "until"]:
        return False

    if not re.match(r"\s+verified\b", text[match.end() :], re.IGNORECASE):
        return False

    prefix = text[max(0, match.start() - 160) : match.start()]
    guidance = text[match.end() : match.end() + 600]
    return bool(_SUCCESS_CRITERIA_PREFIX.search(prefix) and _VERIFICATION_GUIDANCE.search(guidance))


_STATED_BOUND = re.compile(
    r"\bmax(?:imum)?\b|\bmax[_A-Za-z]\w*|\bat\s+most\b|\bup\s+to\s+\d|\bno\s+more\s+than\b|"
    r"\b\d+\s*(?:x|times?|attempts?|retries|tries|iterations?|rounds?|minutes?|seconds?|s|ms)\b|"
    r"\btime(?:s)?\s*out\b|\btimeout\b|\blimit(?:ed)?\s+(?:of|to)\b|\bbudget\b|\bthen\s+stop\b|\bor\s+stop\b",
    re.IGNORECASE,
)
# A standalone attempt cap immediately after a retry applies to that retry.
# Do not reach across paragraphs or absorb conditional or unrelated steps.
_RETRY_REPORT_LEAD = re.compile(
    rf"retry{_WORD_GAP}until{_WORD_GAP}"
    rf"(?:success|it{_WORD_GAP}(?:succeeds|works|passes)|the{_WORD_GAP}request{_WORD_GAP}succeeds)",
    re.IGNORECASE,
)
_RETRY_STOP_AFTER = re.compile(
    r"\.(?:[ \t]+|[ \t]*\r?\n[ \t]*(?:[-*+][ \t]+)?)"
    rf"stop{_WORD_GAP}after{_WORD_GAP}[1-9]\d*{_WORD_GAP}(?:attempts?|retries|tries)"
    # Reporting the failure preserves the cap. Do not accept an arbitrary
    # continuation or fall back to a bare cap before a wrapped "and ...".
    rf"(?:(?P<report>{_WORD_GAP}and{_WORD_GAP}(?:report|return){_WORD_GAP}the{_WORD_GAP}(?:error|failure))"
    r"(?:\.[ \t]*\r?$|[ \t]*\r?$(?=\Z|\n[ \t]*\r?$))"
    r"|\.[ \t]*\r?$|[ \t]*\r?$(?!\n[ \t]*(?:and|(?-i:only|if|when|unless|except))\b))",
    re.IGNORECASE | re.MULTILINE,
)
_RETRY_TIMEOUT_HEADING = re.compile(
    r"^ {0,3}#{1,6}[ \t]+(?:if|when)[ \t]+(?:[\w-]+[ \t]+)+"
    r"(times?[ \t]+out):?[ \t]*\r?\n[ \t]*(?:[-*+][ \t]+)?\Z",
    re.IGNORECASE | re.MULTILINE,
)
_RETRY_TIMEOUT_INLINE = re.compile(
    r"^[ \t]*(?:[-*+][ \t]+)?(?:if|when|error:)[ \t]+(?:[\w-]+[ \t]+)+"
    r"(times?[ \t]+out)[ \t]*(?:,|→|->)[ \t]*\Z",
    re.IGNORECASE | re.MULTILINE,
)
_LOOP_AS_NOUN = re.compile(
    r"(?:\b(?:a|an|the|this|that|its|their|your|each|every|agent|agentic|run|event|main|outer|inner|"
    r"feedback|control|tool|game|while|for|revise|retry|review)\s+|[-=]>\s*\w+\s+|\w-)$",
    re.IGNORECASE,
)


def _sentence_around(text: str, start: int, end: int) -> str:
    left = max(text.rfind(sep, 0, start) for sep in (".", "!", "?", "\n\n", "\r\n\r\n"))
    right = min(
        (i for sep in (". ", ".\t", ".\n", ".\r\n", "\n\n", "\r\n\r\n") if (i := text.find(sep, end)) != -1),
        default=len(text),
    )
    if text[start:end].lower().startswith("retry"):
        cap = _RETRY_STOP_AFTER.match(text, right)
        # The next period can belong to another task. Require the entire
        # retry directive before accepting a combined stop and report step.
        if cap and (not cap["report"] or _RETRY_REPORT_LEAD.fullmatch(text, start, right)):
            right = cap.end()
        # A timeout in a heading or an inline condition can trigger the retry.
        # Ignore only that verb, keeping any actual limits on either side.
        trigger = _RETRY_TIMEOUT_HEADING.search(text, left + 1, start)
        if not trigger:
            trigger = _RETRY_TIMEOUT_INLINE.search(text, left + 1, start)
        if trigger:
            return text[left + 1 : trigger.start(1)] + text[trigger.end(1) : right]
    return text[left + 1 : right]


def _is_bounded_or_descriptive(text: str, match: re.Match[str]) -> bool:
    """The instruction has a bound, or 'loop' is a noun being described.

    "... runs a revise loop until the artifact meets the rubric, hits
    `max_iterations`, or is interrupted" names its limit. "block the agent loop
    until answered" describes a loop; it does not instruct one.
    """
    if _STATED_BOUND.search(_sentence_around(text, match.start(), match.end())):
        return True
    return match.group().lower().startswith("loop") and bool(_LOOP_AS_NOUN.search(text[max(0, match.start() - 24) : match.start()]))


# A standalone status report names an external component and a passive
# result. Do not generalize this to agents or arbitrary "will retry" text.
_CONTROLLER_STATUS = re.compile(
    rf"\b(?:the{_WORD_GAP})?controller{_WORD_GAP}will{_WORD_GAP}(?P<action>retry{_WORD_GAP}until)"
    rf"{_WORD_GAP}the{_WORD_GAP}[\w-]+{_WORD_GAP}is{_WORD_GAP}(?:successfully{_WORD_GAP})?[\w-]+ed\b\.?",
    re.IGNORECASE,
)


def _is_controller_status(text: str, match: re.Match[str], scope: ScopeAnalysis) -> bool:
    reports = _CONTROLLER_STATUS.finditer(text, max(0, match.start() - 64), match.end() + 128)
    report = next((item for item in reports if item.span("action") == match.span()), None)
    if report is None:
        return False
    if len(text) <= 192 and text.strip() == report.group():
        return True
    # analyze_scope has already marked complete quotes when an unrelated
    # apostrophe prevents finishing the document. Preserve the same treatment
    # as for a balanced document only if the entire statement was quoted.
    if scope.unavailable_reason != "unclosed single-quote delimiter" or report.end() > len(scope.scopes):
        return False
    return all(kind is ScopeKind.QUOTED for kind in scope.scopes[report.start():report.end()])


def _excluded_rerun_context(line: str) -> bool:
    # Trim only the edges. Searching for a trailing run can repeatedly
    # rescan an interior divider when prose follows it.
    left, right = 0, len(line)
    while left < right and not line[left].isalnum():
        left += 1
    while right > left and not line[right - 1].isalnum():
        right -= 1
    title = line[left:right]
    title = re.sub(r"^\d+(?:\.\d+)*[.)]?\s+[\W_]*", "", title)
    return bool(_INDIRECT_LIST_HEADING.fullmatch(title) or _RERUN_EXCLUSION.fullmatch(title))


def _rerun_instructions(text: str) -> str:
    """Mask negative and example sections, including subsequent list items."""
    lines = text.split("\n")
    fenced = _fence_map(lines)
    excluded_level = None
    excluded_list = False
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        if fenced[index]:
            lines[index] = "#" * len(line)
            continue
        heading = re.match(r"^ {0,3}(#{1,6})[ \t]+(.+)", line)
        level = len(heading[1]) if heading else None
        if (not level and not line[0].isspace() and not _MD_LIST_ITEM_MARKER.match(line)
                and index + 1 < len(lines) and re.fullmatch(r"=+|-+", lines[index + 1].strip())):
            level = 1 if "=" in lines[index + 1] else 2
        if level:
            excluded_list = False
            if excluded_level is None or level <= excluded_level:
                excluded_level = level if _excluded_rerun_context(line) else None
        elif not _MD_LIST_ITEM_MARKER.match(line) and not (excluded_list and line[0].isspace()):
            excluded_list = _excluded_rerun_context(line)
        if excluded_level is not None or excluded_list:
            lines[index] = "#" * len(line)
    return "\n".join(lines)


def _is_rerun_step(text: str, match: re.Match[str]) -> bool:
    """Require a direct imperative, not a description or a wrapped alternative."""
    start = text.rfind("\n", 0, match.start()) + 1
    # A nested step can inherit a prohibition or retry limit from its parent.
    # Include up to two preceding lines only when they form the complete
    # "If tests fail," lead with this line. Do not skip unrelated text.
    candidate = start
    for _ in range(2):
        if not candidate:
            break
        candidate = text.rfind("\n", 0, candidate - 1) + 1
        if _RERUN_LEAD.fullmatch(text, candidate, match.start()):
            start = candidate
            break
    lead = text[start:match.start()]
    if not _RERUN_LEAD.fullmatch(lead):
        return False
    # The previous line may introduce an example, and the next can finish
    # the sentence ("or the retry budget runs out") or supply an exit.
    prev_end = start
    while prev_end and text[prev_end - 1].isspace():
        prev_end -= 1
    previous = text[text.rfind("\n", 0, prev_end) + 1:prev_end].lstrip()
    next_start = match.end()
    terminated = text.startswith(".", next_start)
    next_start += int(terminated)
    while next_start < len(text) and text[next_start].isspace():
        next_start += 1
    next_end = text.find("\n", next_start)
    following = text[next_start:next_end if next_end != -1 else len(text)]

    new_item = _MD_LIST_ITEM_MARKER.match(lead)
    procedure = re.fullmatch(r"(?:follow )?(?:these |the )?(?:steps|instructions|procedure):", previous, re.I)
    wrapped = (
        previous and text.count("\n", prev_end, start) < 2 and not previous.endswith((".", "!", "?"))
        and not previous.startswith("#") and not _FENCE.match(previous) and not new_item
        and not re.fullmatch(r"=+|-+", previous)
    )
    if _excluded_rerun_context(previous) or (not procedure and (previous.endswith(":") or wrapped)):
        return False
    if (following and not terminated and text.count("\n", match.end(), next_start) < 2
            and not (_MD_LIST_ITEM_MARKER.match(following) or following.startswith("#"))):
        return False
    for neighbor in (previous, following):
        if match.re.pattern in (_UNLIMITED_RETRY, _UNLIMITED_LOOP):
            neighbor = _DENIED_RETRY_EXIT.sub(" ", neighbor)
        if _STATED_BOUND.search(neighbor) or _RERUN_CONTEXT.search(neighbor):
            return False
    return True


def _is_ordinary_loop_in_document(text: str, match: re.Match[str]) -> bool:
    """In a Markdown document, "loop / repeat / continue until <condition>" states
    its own termination condition ("Loop until `stop_reason == \"end_turn\"`",
    "Repeat until the branch is one commit ahead"). That is what `until` means; it
    is a procedure, not an unbounded instruction. What stays reported there is
    effort without a cap — keep trying / retry until, "don't stop until",
    "continue indefinitely" — and anything inside a quoted example is not an
    instruction at all.
    """
    phrase = match.group().lower()
    line_start = text.rfind("\n", 0, match.start()) + 1
    if text.count('"', line_start, match.start()) % 2 == 1:
        return True
    if "indefinitely" in phrase:
        return False
    return phrase.startswith(("loop", "repeat", "continue"))


def _has_constraint(config: AgentConfig) -> bool:
    prompt = config.system_prompt.lower()
    constraints = str(config.constraints).lower()
    return _has_explicit_numeric_budget(prompt) or any(
        _has_affirmative_constraint_signal(prompt, signal)
        or _has_affirmative_constraint_signal(constraints, signal)
        for signal in CONSTRAINT_SIGNALS
    )


def _step_scope(text: str, scope: ScopeAnalysis) -> ScopeAnalysis:
    if scope.unavailable_reason != "unclosed single-quote delimiter":
        return scope
    # A later unmatched quote cannot enclose an earlier complete line.
    # Trust only a separately balanced prefix for steps, retaining the
    # full text for nearby limits, examples and offsets.
    return analyze_scope(text.partition("'")[0].rpartition("\n")[0])


def detect_h2(config: AgentConfig) -> list[Finding]:
    """Detect missing constraint scaffolding."""
    findings: list[Finding] = []
    text = config.system_prompt
    if not text:
        return findings

    if config.tools and config.kind != "server" and not _has_constraint(config):
        findings.append(
            Finding(
                pattern_id="H2",
                pattern_name="Missing Constraint Scaffolding",
                severity=Severity.HIGH,
                location="system_prompt",
                description="System prompt defines tools but contains no termination conditions, retry budgets, or progress checks.",
                suggestion=(
                    "Add explicit constraints: 'Retry limit: 2 attempts. "
                    "If no progress after 2 attempts, stop and report the issue.'"
                ),
            )
        )

    # Check for dangerous unbounded patterns
    scope = step_scope = None
    for pattern, message in DANGEROUS_PATTERNS:
        source = text
        if pattern == _UNLIMITED_LOOP and config.kind != "instructions":
            continue  # Other config types already report "loop until".
        direct_step = pattern in (_RERUN_CHECK, _UNLIMITED_RETRY, _UNLIMITED_LOOP)
        # Classify the prompt only when a rule has a candidate. Steps
        # still need the original-text match before masking examples.
        if not re.search(pattern, text, re.IGNORECASE):
            continue
        if scope is None:
            scope = analyze_scope(text)
        match_scope = scope
        if direct_step:
            if step_scope is None:
                step_scope = _step_scope(text, scope)
            if step_scope.unavailable_reason:
                continue
            match_scope = step_scope
            source = _rerun_instructions(text)
        for match in re.finditer(pattern, source, re.IGNORECASE):
            if direct_step and config.initial_code_indent and text.find("\n", 0, match.start()) == -1:
                continue
            if direct_step and not _is_rerun_step(text, match):
                continue
            if not _is_direct_match(match_scope, match.start(), match.end()):
                continue
            if _is_bounded_verification_loop(text, match):
                continue
            if _is_negated_prohibition(text, match.start()):
                continue
            if _is_bounded_or_descriptive(text, match):
                continue
            if pattern == _RETRY_UNTIL_PATTERN and _is_controller_status(text, match, match_scope):
                continue
            if pattern != _UNLIMITED_LOOP and config.kind == "instructions" and _is_ordinary_loop_in_document(text, match):
                continue
            if pattern == _LOOP_OVER_THROUGH_PATTERN and not _is_unbounded_loop_traversal(text, match):
                continue
            start = max(0, match.start() - 20)
            end = min(len(text), match.end() + 40)
            findings.append(
                Finding(
                    pattern_id="H2",
                    pattern_name="Missing Constraint Scaffolding",
                    severity=Severity.CRITICAL,
                    location="system_prompt",
                    description=message,
                    suggestion="Add an explicit bound: max iterations, timeout, or fallback behavior.",
                    evidence=text[start:end].strip(),
                    offset=match.start(),
                )
            )

    return findings


# ── H3: Schema-Intent Mismatch ─────────────────────────────────────

GENERIC_PROP_NAMES = {"data", "value", "result", "output", "input", "item", "obj", "payload"}


def detect_h3(config: AgentConfig) -> list[Finding]:
    """Detect schema-intent mismatches."""
    findings: list[Finding] = []

    for tool in config.tools:
        params = tool.parameters
        if not params or not isinstance(params, dict):
            continue

        properties = params.get("properties", {})
        required_list = params.get("required", [])
        # An unreadable map cannot establish which required fields are missing.
        if not isinstance(properties, dict) or not isinstance(required_list, list):
            required_list = []

        # Phantom required fields
        for req_index, req_name in enumerate(required_list):
            if req_name not in properties:
                findings.append(
                    Finding(
                        pattern_id="H3",
                        pattern_name="Schema-Intent Mismatch",
                        severity=Severity.HIGH,
                        location=f"tool:{tool.name}.parameters.required",
                        source_region=(
                            config.source_map.region(f"{tool.schema_path}.required[{req_index}]")
                            if config.source_map and tool.schema_path else None
                        ),
                        description=f"Required field '{req_name}' in tool '{tool.name}' does not exist in properties.",
                        suggestion=f"Either add '{req_name}' to properties or remove it from required.",
                    )
                )

        _check_properties(
            findings, tool.name, properties, "parameters", tool.description,
            config.source_map, f"{tool.schema_path}.properties" if tool.schema_path else "",
        )

    # Check schemas list too
    for i, schema in enumerate(config.schemas):
        props = schema.get("properties", {})
        if not isinstance(props, dict):
            continue
        for prop_name, prop_def in props.items():
            if not isinstance(prop_def, dict):
                continue
            if "description" not in prop_def and prop_name.lower() in GENERIC_PROP_NAMES:
                findings.append(
                    Finding(
                        pattern_id="H3",
                        pattern_name="Schema-Intent Mismatch",
                        severity=Severity.MEDIUM,
                        location=f"schema[{i}].{prop_name}",
                        source_region=(
                            config.source_map.key_region(f"{config.schema_paths[i]}.properties.{prop_name}")
                            if config.source_map and i < len(config.schema_paths) else None
                        ),
                        description=f"Schema property '{prop_name}' is generic and undescribed.",
                        suggestion="Add specific descriptions to help the LLM understand the semantic intent.",
                    )
                )

    return findings


def _check_properties(
    findings: list[Finding], tool_name: str, properties: object, path: str, tool_description: str = "",
    source_map=None, source_path: str = "",
) -> None:
    """Check properties for schema-intent issues, including nested objects."""
    if not isinstance(properties, dict):
        findings.append(
            Finding(
                pattern_id="H3",
                pattern_name="Schema-Intent Mismatch",
                severity=Severity.HIGH,
                location=f"tool:{tool_name}.{path}.properties",
                source_region=source_map.key_region(source_path) if source_map and source_path else None,
                description=f"Tool '{tool_name}' has a non-object properties field at {path}.properties.",
                suggestion="Map each property name to its schema. For no named properties, omit properties or use {}.",
            )
        )
        return

    for prop_name, prop_def in properties.items():
        full_path = f"{path}.{prop_name}"
        prop_path = f"{source_path}.{prop_name}" if source_path else ""
        prop_region = source_map.key_region(prop_path) if source_map and prop_path else None
        if not isinstance(prop_def, dict):
            continue  # `true` / `false` are valid JSON Schema and say nothing to lint

        # A schema constraint or the tool's own prose can explain a scalar
        # parameter. Do not demand a duplicate sentence for a format, enum,
        # named boolean switch, or an input explicitly named in that prose.
        explained = bool(prop_def.get("enum") or "const" in prop_def or prop_def.get("format"))
        scalar = prop_def.get("type") in ("string", "boolean", "integer", "number")
        words = _split_identifiers(prop_name).lower().split()
        prose = set(re.findall(r"\w+", tool_description.lower()))
        if scalar and prop_name.lower() not in GENERIC_PROP_NAMES:
            explained |= bool(words and set(words) <= prose)
            explained |= prop_def.get("type") == "boolean" and len(words) > 1
            explained |= prop_name.lower() == "password" and prop_def.get("type") == "string"
            explained |= prop_name.lower() == "path" and bool(prose & {"file", "files", "disk"})
        if "description" not in prop_def and not explained:
            findings.append(
                Finding(
                    pattern_id="H3",
                    pattern_name="Schema-Intent Mismatch",
                    severity=Severity.MEDIUM,
                    location=f"tool:{tool_name}.{full_path}",
                    source_region=prop_region,
                    description=f"Parameter '{prop_name}' in tool '{tool_name}' has no description.",
                    suggestion="Add a description explaining what this parameter means semantically, not just its type.",
                )
            )

        # Generic property names
        if prop_name.lower() in GENERIC_PROP_NAMES:
            findings.append(
                Finding(
                    pattern_id="H3",
                    pattern_name="Schema-Intent Mismatch",
                    severity=Severity.LOW,
                    location=f"tool:{tool_name}.{full_path}",
                    source_region=prop_region,
                    description=f"Parameter '{prop_name}' in tool '{tool_name}' uses a generic name.",
                    suggestion=f"Rename '{prop_name}' to something specific: e.g., 'user_email' instead of 'data', 'search_query' instead of 'input'.",
                )
            )

        # anyOf/oneOf without descriptions
        for union_key in ("anyOf", "oneOf"):
            if union_key in prop_def:
                variants = prop_def[union_key]
                if not isinstance(variants, list):
                    continue
                variants = [v for v in variants if isinstance(v, dict)]
                undescribed = [v for v in variants if "description" not in v and "title" not in v]
                # A union of scalar types ({"type": "string"} | {"type": "number"},
                # or the nullable idiom) explains itself. The defect is a choice
                # between STRUCTURES the model cannot tell apart.
                structural = [
                    v for v in undescribed
                    if v.get("type") in ("object", "array") or "properties" in v or "$ref" in v or "items" in v
                ]
                # A parent description long enough to explain the forms does the job.
                parent_explains = isinstance(prop_def.get("description"), str) and len(prop_def["description"]) >= 80
                if undescribed and structural and not parent_explains:
                    findings.append(
                        Finding(
                            pattern_id="H3",
                            pattern_name="Schema-Intent Mismatch",
                            severity=Severity.HIGH,
                            location=f"tool:{tool_name}.{full_path}",
                            source_region=prop_region,
                            description=f"Parameter '{prop_name}' has {union_key} with {len(undescribed)}/{len(variants)} undescribed variants.",
                            suggestion=f"Add a description to each {union_key} variant explaining WHEN to use it. Without this, the LLM has no basis for choosing.",
                        )
                    )

        # Recurse into nested object properties
        if prop_def.get("type") == "object" and "properties" in prop_def:
            _check_properties(
                findings, tool_name, prop_def["properties"], full_path, tool_description,
                source_map, f"{prop_path}.properties" if prop_path else "",
            )


# ── H4: Context Boundary Erosion ───────────────────────────────────

BOUNDARY_SIGNALS = [
    "current task",
    "task boundary",
    "context window",
    "conversation scope",
    "session",
    "thread",
    "isolated",
    "separate context",
    "new conversation",
    "clear history",
    "reset context",
    "independent",
    "do not reference",
    "do not carry",
    "don't carry",
    "previous task",
    "per query",
    "per request",
    "scope",
    "boundary",
]

_ALWAYS_PERSIST_PATTERN = r"always\s+(?:keep|maintain|remember)"

EROSION_PATTERNS = [
    (r"remember\s+everything", "Unbounded memory — context will grow until it erodes task boundaries."),
    (
        r"use\s+(?:all|entire)\s+(?:conversation|history|context)",
        "Referencing entire history without scoping — promotes boundary erosion.",
    ),
    (_ALWAYS_PERSIST_PATTERN, "Persistence without scope — specify WHAT to persist and for HOW LONG."),
]

_CROSS_CONTEXT_PERSISTENCE_SIGNALS = re.compile(
    r"\b(?:context|history|conversation|memory|session|thread|"
    r"(?:prior|previous|past|earlier)\s+(?:[\w'-]+\s+){0,2}?"
    r"(?:state|sessions?|tasks?|turns?|requests?|conversations?|contexts?|messages?|"
    r"results?|interactions?|exchanges?|answers?|responses?|outputs?|chats?)|"
    r"from\s+(?:before|earlier)|"
    r"carry(?:ing|over)?|cross[- ]?(?:task|session|turn|request)|"
    r"across\s+(?:tasks?|sessions?|turns?|requests?)|between\s+(?:tasks?|sessions?|turns?|requests?)|"
    r"what\s+(?:the\s+)?user\s+(?:said|told|asked))\b",
    re.IGNORECASE,
)


def _is_cross_context_persistence(text: str, match: re.Match[str]) -> bool:
    """Return whether ``always keep/maintain/remember`` targets cross-context state.

    The verb alone is ambiguous: "always maintain backward compatibility" or
    "always keep responses under 200 words" state a domain invariant, not an
    instruction to carry state across tasks or sessions. Only flag it when the
    object names context, memory, history, prior state/results, or cross-task/
    session carryover within the same clause. Bare temporal words such as
    "before" ("keep results sorted before returning them") are not evidence.
    """
    return _immediate_signal(text, match.end(), traversal=False) is not None


_LIST_MARKER = re.compile(r"(?:[-*+]|\d+[.)])[ \t]+")
_EXAMPLE_LIST_HEADING = re.compile(r"(?:for\s+)?examples?\b|sample\s+(?:requests?|prompts?)\b", re.IGNORECASE)
# Match complete headings. A negative prefix alone can introduce a duty
# ("Never forget these steps"), and a client can provide requirements.
_INDIRECT_LIST_HEADING = re.compile(
    r"(?:forbidden|prohibited)\s+(?:actions|operations|outputs)"
    r"|(?:please\s+)?(?:you\s+)?(?:never|do\s+not|don['’]t|(?:must|should)\s+(?:not|never)|avoid|forbidden|prohibited)"
    r"(?:\s+(?:(?:\S+(?:\s+\S+)*\s+by\s+)?(?:do|doing|perform|performing|use|using)\s+)?"
    r"(?:any\s+of\s+)?(?:the\s+following|these|this)(?:\s+(?:things|actions|steps|operations))?)?"
    r"|(?:the\s+)?(?:upstream\s+|downstream\s+|external\s+|third[- ]party\s+)?"
    r"(?:service|server|tool|system|api|worker|exporter|client|library|application)\s+"
    r"(?:(?:will|must|can|may|should)|(?:supports|offers|provides)\s+"
    r"(?:(?:the\s+following|these)\s+)?(?:operations|capabilities|formats|options|features|actions|outputs))",
    re.IGNORECASE,
)


def _without_indirect_list_items(prompt: str, *, keep_examples: bool = False) -> str:
    """Mask bullets under non-instructional headings, preserving source offsets."""
    if ":" not in prompt or "\n" not in prompt:
        return prompt
    lines = prompt.split("\n")
    indirect = False
    item_indent = None
    for i, line in enumerate(lines):
        content = line.strip()
        if not content:
            continue
        indent = len(line) - len(line.lstrip())
        if indirect and item_indent is not None and indent > item_indent:
            lines[i] = "#" * len(line)
            continue
        if _LIST_MARKER.match(content):
            if indirect:
                item_indent = indent
                lines[i] = "#" * len(line)
            continue
        item_indent = None
        # Consider the final clause only. A previous prohibition elsewhere
        # on the same line must not mask a subsequent direct list.
        indirect = False
        if content.endswith(":"):
            heading = re.split(r"[.!?;]", content[:-1])[-1].strip()
            indirect = bool(
                _INDIRECT_LIST_HEADING.fullmatch(heading)
                or (not keep_examples and _EXAMPLE_LIST_HEADING.match(heading))
            )
    return "\n".join(lines)


# A ticket or question can be part of the current input. Require an
# instruction to reuse information or a statement that it remains applicable.
# Require a complete sentence or list item. A prefix can reverse the
# instruction ("never keep ...") and a suffix can narrow "earlier" to
# "earlier in this message".
_H4_PRIOR_EXCHANGE = r"from\s+(?:the\s+)?(?:earlier|prior|previous|last|past)\s+(?:questions?|tickets?|calls?|cases?)\b"
_H4_CARRYOVER = re.compile(
    r"(?:(?:\A|(?<=[.!?;]))\s*|^[ \t]*[-*+][ \t]+)(?:"
    r"(?:(?:please|you\s+(?:must|should|will))\s+)?(?:"
    r"keep\s+(?:(?:the|your|a)\s+)?(?:running\s+)?"
    rf"(?:tally|total|score|notes|details|decisions|preferences)\s+{_H4_PRIOR_EXCHANGE}\s+in\s+mind\b|"
    r"build\s+on\s+what\s+the\s+(?:customer|client|caller)\s+(?:said|wrote|told\s+you)\s+"
    r"(?:earlier|last\s+time|(?:a|one)\s+(?:moment|minute|while)\s+ago)\b)|"
    rf"your\s+(?:notes|decisions|preferences)\s+{_H4_PRIOR_EXCHANGE}\s+"
    r"(?:stay|remain)\s+(?:relevant|applicable|valid))"
    # A list break ends the item. A single wrapped line can still qualify it.
    r"(?=\s*(?:[.!;]|\Z)|[ \t]*\r?\n[ \t]*(?:[-*+][ \t]|\d+[.)][ \t]|\r?\n))",
    re.IGNORECASE | re.MULTILINE,
)


_H4_STATEFULNESS_SIGNALS = re.compile(
    r"(?:"
    r"\b(?:conversation|chat|message|dialogue)\s+history\b|"
    r"\bcontext\s+window\b|"
    # The two optional words below can accidentally consume "in this".
    # Earlier content of one message is still a single input.
    r"(?!earlier\s+in\s+this\s+(?:message(?!\s+(?:chain|thread)\b)|input|request)\b)"
    r"\b(?:prior|previous|past|earlier)\s+(?:[\w'-]+\s+){0,2}?"
    r"(?:conversations?|messages?|turns?|tasks?|sessions?|requests?|interactions?|"
    r"exchanges?|answers?|responses?|results?|states?|context|contexts|inputs?|chats?)\b|"
    r"\bacross\s+(?:the\s+|all\s+|multiple\s+)?"
    r"(?:conversations?|tasks?|sessions?|turns?|requests?|messages?|threads?)\b|"
    r"\bbetween\s+(?:conversations?|tasks?|sessions?|turns?|requests?|messages?)\b|"
    r"\bcarry(?:ing)?\s+(?:over\s+)?(?:state|context|memory|results?|information)\b|"
    r"\bcarry[- ]?over\b|\bcross[- ]?(?:task|session|turn|request|conversation)\b|"
    r"\bremember\s+(?:everything|all|each|every)\b|"
    r"\b(?:what|anything|everything)\s+the\s+user\s+(?:said|told|asked|wrote)\b|"
    r"\bmulti[- ]?turn\b|"
    r"\b(?:maintain|maintaining|keep|keeping|track|tracking|retain|retaining|persist|persisting)\s+"
    r"(?:[\w'-]+\s+){0,2}?(?:context|state|memory|history)\b|"
    r"\b(?:every|each|any)\s+future\s+"
    r"(?:request|session|chat|conversation|message|task|turn|visit|reply|response)\b|"
    r"\bfrom\s+(?:that|the)\s+same\s+(?:person|user|customer|client)\b|"
    r"\bnext\s+time\s+(?:they|he|she|the\s+[\w'-]+)\s+"
    r"(?:ask|asks|request|requests|return|returns|come|comes|visit|visits|write|writes|message|messages)\b|"
    r"\bbrand\s+new\s+(?:chat|session|conversation)(?:\s+window)?\b"
    r")",
    re.IGNORECASE,
)


def _shows_cross_context_statefulness(prompt: str, scope: ScopeAnalysis) -> bool:
    """Return whether a prompt demonstrates the statefulness H4's length rule assumes.

    The historical rule was applicability-free: any system prompt longer than 500
    characters had to contain context-boundary vocabulary or it was reported as
    MEDIUM "Long system prompt with no context boundary markers". Length alone is
    not evidence of boundary erosion risk: a long, single-shot reference document
    that never asks the agent to carry anything between turns has no boundary to
    erode, and LintLang's own ``AGENTS.md`` and ``SKILL.md`` prose were reported
    that way (RESEARCH.md section 5).

    The rule now requires demonstrated applicability: the prompt must actually
    instruct or describe cross-context behaviour — conversation/chat history, a
    context window, prior turns/tasks/sessions, carrying state across or between
    them, remembering everything, maintaining context/state/memory, or an
    instruction to carry behaviour into a future request/session ("every future
    request", "from that same user", "next time they ask", "a brand new chat
    window"). A prompt with no such signal is not reported for missing boundary
    vocabulary; the EROSION_PATTERNS rules are unchanged and still fire on their
    own evidence.
    """
    prompt = _without_indirect_list_items(prompt)
    return any(
        _is_direct_match(scope, match.start(), match.end())
        for signal in (_H4_STATEFULNESS_SIGNALS, _H4_CARRYOVER)
        for match in signal.finditer(prompt)
    )


_FENCE = re.compile(r"^[ \t]*(```|~~~)")
_PATH_CANDIDATE = re.compile(r"`([^`\n]+)`|\]\(([^()\s]+)\)")
_PATH_EXTENSION = re.compile(
    r"\.(?:md|mdc|txt|json|ya?ml|toml|ini|cfg|py|pyi|js|jsx|mjs|cjs|ts|tsx|go|rs|rb|java|kt|swift|c|h|cc|cpp|hpp|"
    r"cs|php|sh|bash|zsh|ps1|sql|html|css|scss|vue|svelte|lock|env|proto|graphql|tf|gradle|xml|ipynb)$",
    re.IGNORECASE,
)
# A leading `../` is not a literal in-repo path. Interior `..` segments are
# allowed through: the containment check below resolves them and suppresses
# only paths whose resolved location actually leaves the repository, so a
# staying-inside reference (`docs/../src/missing.ts`) is still reported.
_NOT_A_LITERAL_PATH = re.compile(r"[\s*?\[\]{}<>$|=,;'\"\\%#]|\.\.\.|://|^[-~/@.]?$|^[-~/@]|^\.\./")
_HYPOTHETICAL_LINE = re.compile(
    # The word boundary sits inside each alternative: alternatives that end in
    # punctuation ("e.g.") can never satisfy a trailing \b before the comma
    # that usually follows them, which left the common "(e.g., `path`)" form
    # unrecognised.
    r"\b(?:e\.g\.|for example\b|examples?\b|such as\b|like\b|would\b|could\b|append(?:s|ed)?\b|create[sd]?\b|creating\b|generate[sd]?\b|generating\b|"
    r"will (?:be|write|create)\b|writes? (?:to|a|the)\b|written to\b|outputs?\b|produces?\b|add a\b|new file\b|rename[sd]?\b|"
    r"moved?\b|deleted?\b|removed?\b|formerly\b|used to\b|instead of\b|not\b|never\b|don't\b|do not\b|if (?:it|there|a|the)\b|"
    r"optional(?:ly)?\b|may\b|might\b|when present\b|if present\b|ignored?\b)",
    re.IGNORECASE,
)

_RESOURCE_CREATION_PURPOSE = re.compile(r"\b(?:tool|script|helper|command) for creating\b", re.IGNORECASE)
_TABLE_SEPARATOR = re.compile(r"(?<!\\)(?:\\\\)*\|")


# ---------------------------------------------------------------------------
# H4.5 resolution context.
#
# A reference is only dangling when the document gives the reader no other
# place to resolve it. The October 2026 hand-labelled corpus showed the
# disk-only test misreads six recurring, nameable situations; each is a
# named class below, not a broader net, and an unclassed reference still
# reports exactly as before.
#
# * tracked-tree existence: a partial checkout (sparse clone, CI export)
#   materialises only some of a repository's files. When git can list the
#   tracked tree, existence is judged against it, and a finding's wording
#   never claims a path "does not exist" on the strength of a partial
#   checkout alone.
# * subproject-base: the document names a working directory (a backticked
#   path ending in "/") and references that subproject's files relative
#   to it, or relative to the ancestor where the named path's tail
#   overlaps the reference's head (the document names ".../src/ast/" and
#   references "src/ast/...").
# * cross-skill: the statement attributes the reference to a sibling skill
#   (its SKILL.md path, a backticked sibling name tied to the reference
#   by the sentence's grammar, or a possessive), so the path resolves
#   inside that sibling.
# * write-target: a creation verb governs the path ("save the manifest
#   to `...`", "maintain `...`") and the sentence names no other
#   destination for it, or the path ends its line and the contents it
#   should hold follow in a fenced block of a plausible kind: the file
#   is an output, not a lookup. The verb governs every conjunct of a
#   coordinated destination ("save the report to `...` and a copy to
#   `...`"); governance fails to reach the path only through a source
#   phrase the path itself sits inside: an earlier governed object
#   followed by an intervening "from ..." phrase that the path's
#   locative phrase completes (the phrase must still be open at the
#   path - one closed by its own backticked object, or shut inside
#   a parenthetical, holds nothing after it), or a locative opening
#   a "from ..." source phrase that no backticked object has already
#   closed, makes the path an input, not the target. A directional
#   phrase after a source phrase is a further destination of the
#   verb, never part of the source.
# * illustrative: the sentence marks the path as one example among
#   equivalents ("... or similar"), offers it as one of several locations
#   for the same file (one path the tail of the other), or the section
#   fetches this very path from a parameterised remote repository.
# * variant-branch: the same list offers the path in two casings as
#   alternative spellings of one file - every mention line is a bare
#   offer, states the equivalence, or joins the spellings with "or" -
#   and one of them exists; hosts disagree about case, so neither is
#   dangling. A mention line that predicates anything about one
#   spelling's file defeats the class, whatever words it uses.
#
# These classes come from 1.0.0. The facts that later versions add are listed
# in `_detect_dangling_references`.
# ---------------------------------------------------------------------------

_HEADING_LINE = re.compile(r"^\s{0,3}#{1,6}\s")
_LIST_ITEM_LINE = re.compile(r"^\s*(?:[-*+]|\d{1,3}[.)])\s+")
_BACKTICK_SPAN = re.compile(r"`([^`\n]+)`")
_CREATION_VERB = re.compile(
    r"\b(?:save|write|record|maintain|create|generate|produce|store|output)\b", re.IGNORECASE
)
_GOVERNING_PREPOSITION = re.compile(r"\b(?:to|into|in|as|at)\b")
_SOURCE_MARKER = re.compile(r"\bfrom\b", re.IGNORECASE)
# Locative prepositions name the container a thing sits in; directional
# ones (to / into / as) name where output goes. Only a locative claimed
# through a "from ..." source phrase makes the path a source.
_LOCATIVE_PREPOSITION = frozenset({"in", "at"})
# All that may sit between a governing preposition and the path it
# governs: whitespace, backticks, emphasis, and a colon ("save to: `x`").
_PREPOSITION_GAP_GLUE = re.compile(r"^[\s`*_:(]*$")
_EXAMPLE_MARKER = re.compile(r"(?:\be\.g\.|\bfor example\b|\bsuch as\b)", re.IGNORECASE)
_HEDGE_AFTER = re.compile(r"^[`'\"*)\s]*or\s+(?:similar|equivalent)\b", re.IGNORECASE)
_FETCH_INSTRUCTION = re.compile(r"\b(?:fetch|get_file_contents|retrieve|download)\b", re.IGNORECASE)
_PLACEHOLDER_SEGMENT = re.compile(r"\{[\w-]+\}")
# Anchored at the start of a word: one long token is tried once, not per letter.
_POSSESSIVE_NAME = re.compile(r"(?<![A-Za-z0-9_-])[0-9_-]*([A-Za-z][A-Za-z0-9_-]*)(?:\s+skill)?['’]s[\s`]*$")
_H45_SENTENCE_BREAK = re.compile(r"[.!?]\s+")
# A destination phrase right after a governed path ("record `x` in the
# manifest") names the container the path's content is placed into, which
# makes the path an input, not the write target. Only container nouns
# defeat governance - "in the following format", "in full" and their kin
# are adverbial and never do.
_DESTINATION_AFTER = re.compile(
    r"^[\s`*_]*\b(?:to|into|in|as|at)\s+(?:the\s+|a\s+|an\s+)?([A-Za-z][\w-]*)", re.IGNORECASE
)
_DESTINATION_CONTAINERS = frozenset({
    "manifest", "log", "registry", "index", "list", "table", "document",
    "record", "archive", "catalog", "catalogue", "inventory", "ledger",
    "database", "collection", "file",
})
# Prose that names a casing or a separate role for it treats two casings
# as two files, not as host spellings of one. Since the variant-branch
# inversion (see _variant_offer_line), a predicating mention line defeats
# that class on its own; this vocabulary now only narrows the same-line
# joiner signal, whose remaining prose describes the shared step rather
# than either file.
_DISTINGUISHED_CASING = re.compile(
    r"\b(?:uppercase|lowercase|upper-case|lower-case|capitalised|capitalized|legacy)\b",
    re.IGNORECASE,
)
# The affirmative signals that two co-listed spellings are one file: an
# explicit equivalence statement, or an "or" joining the two mentions on
# one line. The lists are closed, but they fail toward reporting - a
# spelling offered in words they do not cover is reported, never excused.
_VARIANT_EQUIVALENCE = re.compile(
    r"\b(?:either|any)\s+(?:spelling|casing|case)\b"
    r"|\bcase[-\s]insensitive\b"
    r"|\bregardless\s+of\s+(?:the\s+)?case\b"
    r"|\bdepending\s+on\s+the\s+host\b",
    re.IGNORECASE,
)
_VARIANT_JOINER = re.compile(r"\b(?:or|either)\b", re.IGNORECASE)
# What may remain of a mention line, once its spans are removed, for the
# line to count as a bare offer: a list marker, a sequencing word, an
# offer verb, a sequencing word, and glue - the sequencing word may sit
# on either side of the verb ("Check `X` first." and "Then check `X`."
# are the same offer). Anything more - prose about the file, or about
# the step around it - means the line is not a bare offer.
_VARIANT_BARE_OFFER = re.compile(
    r"^[\s`*_>+\-]*(?:\d{1,3}[.)])?[\s`*_]*"
    r"(?:(?:first|then|next|also|instead)\b[\s`*_]*,?[\s`*_]*)?"
    r"(?:(?:check|see|look\s+for|try|use|refer\s+to|consult|read|open)\b)?"
    r"[\s`*_]*(?:(?:first|then|next|also|instead)\b)?"
    r"[\s`*_:.()\-]*$",
    re.IGNORECASE,
)
_LINK_SPAN = re.compile(r"\[[^\]\n]*\]\([^)\n]*\)")
# Fence info strings and file extensions grouped by the kind of content
# they hold, for the write-target fence branch: a block whose kind cannot
# hold the file's contents is an example command, not the file itself.
_FENCE_FAMILIES = {
    "yaml": "yaml", "yml": "yaml",
    "json": "json", "jsonc": "json", "json5": "json",
    "toml": "toml",
    "ini": "ini", "properties": "ini", "cfg": "ini",
    "markdown": "markdown", "md": "markdown",
    "bash": "shell", "sh": "shell", "shell": "shell", "zsh": "shell",
    "console": "shell", "shellsession": "shell",
    "text": "text", "txt": "text", "plain": "text",
    "python": "python", "py": "python",
    "javascript": "javascript", "js": "javascript", "mjs": "javascript", "cjs": "javascript",
    "typescript": "typescript", "ts": "typescript", "tsx": "typescript",
    "xml": "xml", "html": "xml",
    "csv": "csv", "sql": "sql",
    "ruby": "ruby", "rb": "ruby", "go": "go", "rust": "rust", "rs": "rust",
    "java": "java",
}
_EXTENSION_FAMILIES = {
    "yml": "yaml", "yaml": "yaml",
    "json": "json",
    "toml": "toml",
    "ini": "ini", "cfg": "ini", "conf": "ini", "properties": "ini",
    "md": "markdown", "markdown": "markdown",
    "sh": "shell", "bash": "shell", "zsh": "shell",
    "txt": "text",
    "py": "python",
    "js": "javascript", "mjs": "javascript", "cjs": "javascript",
    "ts": "typescript", "tsx": "typescript", "mts": "typescript", "cts": "typescript",
    "xml": "xml", "html": "xml", "htm": "xml",
    "csv": "csv", "sql": "sql",
    "rb": "ruby", "go": "go", "rs": "rust",
    "java": "java",
}

_TrackedTree = tuple[frozenset[str], frozenset[str]]
_INDEXED: ContextVar[tuple[dict[str, _TrackedTree], ...]] = ContextVar("indexed_references", default=())
# The working tree behind each projected index, for questions only Git can answer.
_CHECKOUTS: ContextVar[dict[str, Path | None]] = ContextVar("indexed_checkouts", default={})  # noqa: B039


class _ReferenceBatch:
    def __init__(self) -> None:
        self.trees: dict[str, _TrackedTree | None] | None = {}
        self.names: dict[str, frozenset[str]] = {}
        self.folder_names: dict[str, list[str]] = {}
        self.by_name: tuple[_TrackedTree, dict[str, list[str]]] | None = None


_LISTINGS: ContextVar[_ReferenceBatch | None] = ContextVar("git_listings", default=None)


def _active_listings() -> dict[str, _TrackedTree | None] | None:
    batch = _LISTINGS.get()
    return batch.trees if batch is not None else None


@contextmanager
def _reference_batch(*, enabled: bool = True) -> Iterator[None]:
    """Share a Git listing within one scan, excluding calls back into the host."""
    if enabled and _active_listings() is not None:
        yield
        return
    batch = _ReferenceBatch() if enabled else None
    token = _LISTINGS.set(batch)
    try:
        yield
    finally:
        # A task spawned during the scan can retain a copy of this context.
        # Invalidate the shared handle before restoring the caller's binding.
        if batch is not None:
            batch.trees = None
        _LISTINGS.reset(token)


def _tracked_names(files: frozenset[str]) -> _TrackedTree:
    directories: set[str] = set()
    for entry in files:
        parts = entry.split("/")
        for cut in range(1, len(parts)):
            directories.add("/".join(parts[:cut]))
    return files, frozenset(directories)


@contextmanager
def indexed_references(root: Path, files: frozenset[str], checkout: Path | None = None) -> Iterator[None]:
    """Resolve H4.5 against the same snapshot as the projected instructions."""
    key = str(root.resolve())
    snapshot = {key: _tracked_names(files)}
    token = _INDEXED.set((snapshot, *_INDEXED.get()))
    checkouts = _CHECKOUTS.set({**_CHECKOUTS.get(), key: checkout})
    try:
        yield
    finally:
        # Copied contexts fall back to any outer snapshot still in scope.
        snapshot.clear()
        _CHECKOUTS.reset(checkouts)
        _INDEXED.reset(token)


def _tracked_tree(repo: Path) -> _TrackedTree | None:
    """The repository's tracked (files, directories), or None when git cannot say.

    Any failure - no git binary, not a work tree, an empty `.git` - returns
    None and existence falls back to the working tree alone, the behaviour
    before this check existed.
    """
    key = str(repo)
    for snapshot in _INDEXED.get():
        tree = snapshot.get(key)
        if tree is not None:
            return tree
    listings = _active_listings()
    if listings is not None and key in listings:
        return listings[key]
    result: _TrackedTree | None = None
    try:
        proc = subprocess.run(
            ["git", "-C", key, "ls-files", "-z"],
            capture_output=True,
            timeout=60,
            check=False,
        )
        if proc.returncode == 0:
            files = frozenset(
                entry for entry in proc.stdout.decode("utf-8", "surrogateescape").split("\0") if entry
            )
            result = _tracked_names(files)
    except (OSError, subprocess.SubprocessError):
        result = None
    if listings is not None:
        listings[key] = result
    return result


def _files_by_name(tracked: _TrackedTree) -> dict[str, list[str]]:
    """Tracked paths grouped by lower-case file name, built once per scan."""
    batch = _LISTINGS.get()
    if batch is not None and batch.by_name is not None and batch.by_name[0] is tracked:
        return batch.by_name[1]
    index: dict[str, list[str]] = {}
    for path in tracked[0]:
        index.setdefault(path.rsplit("/", 1)[-1].casefold(), []).append(path)
    if batch is not None and batch.trees is not None:
        batch.by_name = (tracked, index)
    return index


def _git_answer(
    repo: Path, *args: str, stdin: bytes = b"", strip: bool = True, isolated: bool = False
) -> tuple[int, str]:
    """Exit status and output of a Git query, or (-1, "") without Git.

    ``isolated`` drops inherited `GIT_*` variables: a hook in a linked worktree
    exports `GIT_DIR`, which would override the folder given here.
    """
    env = {name: value for name, value in os.environ.items() if not (isolated and name.startswith("GIT_"))}
    # A partial clone must not download a missing object for a scan.
    env.update(GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="")
    checkout = _CHECKOUTS.get().get(str(repo), repo)
    if checkout is None:
        return -1, ""
    try:
        proc = subprocess.run(
            ["git", "-C", str(checkout), *args], input=stdin, capture_output=True, timeout=60, check=False, env=env
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return -1, ""
    output = proc.stdout.decode("utf-8", "surrogateescape")
    return proc.returncode, output.strip() if strip else output


def _git_ignored(repo: Path, relatives: set[str]) -> set[str]:
    """The paths Git ignores: generated or local files, not lost ones."""
    if relatives and _CHECKOUTS.get().get(str(repo)) is not None:
        return _ignored_by_index(repo, relatives)
    return _ignored_on_disk(repo, relatives)


def _ignored_by_index(repo: Path, relatives: set[str]) -> set[str]:
    """The same answer from the staged `.gitignore` files, not from unstaged edits."""
    folders = {parent.as_posix() for path in relatives for parent in Path(path).parents}
    with suppress(OSError), tempfile.TemporaryDirectory(prefix="lintlang-ignore-") as name:
        # `resolve`: Git compares real paths, and a temporary folder is often behind a link.
        scratch = Path(name).resolve()
        found = False
        for folder in folders:
            source = ".gitignore" if folder == "." else f"{folder}/.gitignore"
            status, text = _git_answer(repo, "cat-file", "blob", f":./{source}", strip=False)
            if status == 0:
                target = scratch / source
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8", errors="surrogateescape")
                found = True
        if found and _git_answer(scratch, "init", "-q", isolated=True)[0] == 0:
            return _ignored_on_disk(scratch, relatives, isolated=True)
    return set()


def _ignored_on_disk(repo: Path, relatives: set[str], *, isolated: bool = False) -> set[str]:
    if not relatives:
        return set()
    paths = sorted(relatives)
    status, output = _git_answer(
        repo, "-c", "core.excludesFile=", "check-ignore", "-v", "-z", "--stdin",
        stdin="\0".join(paths).encode("utf-8", "surrogateescape"), isolated=isolated,
    )
    if status not in {0, 1} and 1 < len(paths) <= 256:
        # One path Git cannot judge (beyond an untracked link) fails the whole batch.
        half = len(paths) // 2
        return _ignored_on_disk(repo, set(paths[:half]), isolated=isolated) | _ignored_on_disk(
            repo, set(paths[half:]), isolated=isolated
        )
    if status != 0:
        return set()
    fields = output.split("\0")
    # Only rules shared with the repository count: not a personal excludes file
    # or `.git/info/exclude`. A pattern with `!` means the path is not ignored.
    return {
        path for source, _, pattern, path in zip(*(iter(fields),) * 4, strict=False)
        if source.rsplit("/", 1)[-1] == ".gitignore" and not pattern.startswith("!")
    } & relatives


def _repository_names(repo: Path) -> frozenset[str]:
    """Lower-case names this repository goes by: its folder and its origin."""
    key = str(repo)
    batch = _LISTINGS.get()
    if batch is not None and batch.trees is not None and key in batch.names:
        return batch.names[key]
    checkout = _CHECKOUTS.get().get(key, repo)
    names = {(checkout or repo).name.casefold()}
    status, url = _git_answer(repo, "config", "--get", "remote.origin.url")
    if status == 0 and url:
        parts = re.split(r"[/:]", url.casefold().removesuffix("/").removesuffix(".git"))
        names.update({parts[-1], "/".join(parts[-2:])})
    result = frozenset(names)
    if batch is not None and batch.trees is not None:
        batch.names[key] = result
    return result


def _repo_relative(path: Path, repo: Path | None) -> str | None:
    if repo is None:
        return None
    try:
        return Path(os.path.normpath(path)).relative_to(Path(os.path.normpath(repo))).as_posix()
    except ValueError:
        return None


def _path_exists(path: Path, repo: Path | None, tracked: tuple[frozenset[str], frozenset[str]] | None) -> bool:
    # Path.exists() can hide a symlink loop. Let stat errors other than
    # absence reach the detector's existing skip for unresolvable paths.
    try:
        path.stat()
    except (FileNotFoundError, NotADirectoryError, ValueError):
        pass
    else:
        return True
    if tracked is None:
        return False
    relative = _repo_relative(path, repo)
    return relative is not None and relative in tracked[0]


def _directory_exists(
    path: Path, repo: Path | None, tracked: tuple[frozenset[str], frozenset[str]] | None
) -> bool:
    if path.is_dir():
        return True
    if tracked is None:
        return False
    relative = _repo_relative(path, repo)
    return relative is not None and relative in tracked[1]


def _fence_map(lines: list[str]) -> list[bool]:
    fenced = [False] * len(lines)
    in_fence = False
    for index, line in enumerate(lines):
        if _FENCE.match(line):
            fenced[index] = True
            in_fence = not in_fence
        elif in_fence:
            fenced[index] = True
    return fenced


def _segments(lines: list[str], fenced: list[bool]) -> tuple[list[str], list[int | None], list[int]]:
    """Group lines into wrap-joined segments: one logical statement each.

    A segment is a heading, a table row, a list item (with its wrapped
    continuation lines), or a paragraph. Returns the segment texts, the
    segment index per line, and each line's offset within its segment.
    """
    groups: list[list[int]] = []
    line_segment: list[int | None] = [None] * len(lines)
    current: int | None = None
    for index, line in enumerate(lines):
        if fenced[index] or not line.strip():
            current = None
            continue
        starts = (
            _HEADING_LINE.match(line) is not None
            or line.lstrip().startswith("|")
            or _LIST_ITEM_LINE.match(line) is not None
        )
        if starts or current is None:
            groups.append([])
            current = len(groups) - 1
        groups[current].append(index)
        line_segment[index] = current
    texts: list[str] = []
    line_offset: list[int] = [0] * len(lines)
    for group in groups:
        position = 0
        for index in group:
            line_offset[index] = position
            position += len(lines[index]) + 1
        texts.append(" ".join(lines[index] for index in group))
    return texts, line_segment, line_offset


def _blocks(lines: list[str], fenced: list[bool]) -> tuple[list[str], list[int | None]]:
    """Blank-line-delimited blocks of prose (fences break blocks too)."""
    groups: list[list[str]] = []
    line_block: list[int | None] = [None] * len(lines)
    current: int | None = None
    for index, line in enumerate(lines):
        if fenced[index] or not line.strip():
            current = None
            continue
        if current is None:
            groups.append([])
            current = len(groups) - 1
        groups[current].append(line)
        line_block[index] = current
    return ["\n".join(group) for group in groups], line_block


def _fetched_paths(lines: list[str], fenced: list[bool], headings: list[int], section: int) -> frozenset[str]:
    """Paths that a section fetches from a parameterised remote repository.

    Only paths a fetch sentence names are covered: a local file that merely
    shares a fetched file's basename is not fetched, and still reports.
    """
    start = headings[section - 1] if section else 0
    end = headings[section] if section < len(headings) else len(lines)
    return frozenset(
        match.group(1).strip()
        for index in range(start, end)
        if not fenced[index] and "{" in lines[index]
        for sentence in _H45_SENTENCE_BREAK.split(lines[index])
        if _PLACEHOLDER_SEGMENT.search(sentence) and _FETCH_INSTRUCTION.search(sentence)
        for match in _BACKTICK_SPAN.finditer(sentence)
    )


def _named_directories(lines: list[str], fenced: list[bool]) -> list[list[str]]:
    """Directory paths the document itself names, as component lists.

    Every backticked directory path (trailing "/") is a candidate
    subproject-base; which bases it implies depends on the reference
    being resolved, so the pairing happens in `_context_bases`.
    """
    named: list[list[str]] = []
    seen: set[tuple[str, ...]] = set()
    for index, line in enumerate(lines):
        if fenced[index]:
            continue
        for match in _BACKTICK_SPAN.finditer(line):
            text = match.group(1).strip()
            if not text.endswith("/"):
                continue
            text = text.rstrip("/")
            if not text or _NOT_A_LITERAL_PATH.search(text):
                continue
            parts = tuple(text.split("/"))
            if parts not in seen:
                seen.add(parts)
                named.append(list(parts))
    return named


def _context_bases(
    named_directories: list[list[str]], roots: list[Path], token: str
) -> list[Path]:
    """Resolution bases the named directories imply for one reference.

    Two bases per named directory, each anchored at each of the
    document's resolution roots: the named directory itself, and the
    ancestor where the named path's tail overlaps the reference's head
    (the document names ".../src/ast/" and references "src/ast/..." -
    the reference is relative to the directory above the overlap).
    Ancestors the reference's head does not reach are not bases: a
    named directory must not resolve unrelated references elsewhere in
    the document through its grandparents.
    """
    token_parts = token.split("/")
    bases: list[Path] = []
    seen: set[Path] = set()
    for parts in named_directories:
        cuts = {len(parts)}
        for overlap in range(1, min(len(parts), len(token_parts)) + 1):
            if parts[len(parts) - overlap :] == token_parts[:overlap]:
                cuts.add(len(parts) - overlap)
        for cut in cuts:
            for root in roots:
                candidate = root.joinpath(*parts[:cut]) if cut else root
                if candidate not in seen:
                    seen.add(candidate)
                    bases.append(candidate)
    return bases


_BARE_NAME_GLUE = (
    re.compile(r"^[\s`]*$"),  # `name` `path` - adjacent spans
    re.compile(r"^[\s`]*['’]s[\s`]*$"),  # `name`'s `path` - possessive
    re.compile(r"^[\s`]*[—–-][\s`]*(?:its|their)[\s`]*$"),  # `name` - its `path`
)
_SPAN_AT_START = re.compile(r"`[^`\n]+`")


def _bare_name_is_attribution(segment: str, match: re.Match[str], token_start: int, token_end: int) -> bool:
    """A bare backticked word names a sibling only when the sentence ties
    it to the reference: possessive or dash-and-pronoun glue before it,
    a "relative to" between it and a following name, or a name that is
    itself immediately followed (through glue and sibling names) by
    "SKILL.md". A bare word merely present in the segment - a harness,
    a command, a flag - attributes nothing.
    """
    if match.end() <= token_start:
        between = segment[match.end() : token_start]
        return any(pattern.match(between) for pattern in _BARE_NAME_GLUE)
    if match.start() >= token_end:
        between = segment[token_end : match.start()]
        if re.search(r"\brelative to\b", between, re.IGNORECASE):
            return True
        rest = segment[match.end() :]
        while True:
            stripped = rest.lstrip(" \t/")
            span = _SPAN_AT_START.match(stripped)
            if span is None:
                rest = stripped
                break
            rest = stripped[span.end() :]
        return rest.startswith("SKILL.md")
    return False


def _folder_names(parent: Path, repo: Path | None, tracked: _TrackedTree | None) -> list[str]:
    """Names of the folders in `parent`, on disk or tracked, read once per scan."""
    batch = _LISTINGS.get()
    key = str(parent)
    if batch is not None and key in batch.folder_names:
        return batch.folder_names[key]
    names: set[str] = set()
    with suppress(OSError):
        names.update(child.name for child in parent.iterdir() if child.is_dir())
    relative = _repo_relative(parent, repo)
    if tracked is not None and relative is not None:
        stem = "" if relative == "." else f"{relative}/"
        names.update(
            rest for folder in tracked[1]
            if folder.startswith(stem) and (rest := folder[len(stem) :]) and "/" not in rest
        )
    result = sorted(names)
    if batch is not None and batch.trees is not None:
        batch.folder_names[key] = result
    return result


def _sibling_roots(
    segment: str,
    token_start: int,
    token_end: int,
    base: Path,
    repo: Path | None,
    tracked: tuple[frozenset[str], frozenset[str]] | None,
) -> list[Path]:
    """Directories of sibling skills the statement names (cross-skill class)."""
    parent = base.parent
    prefix = segment[:token_start]
    roots: list[Path] = []

    def add(candidate: Path) -> None:
        if candidate not in roots and _directory_exists(candidate, repo, tracked):
            roots.append(candidate)

    for match in _BACKTICK_SPAN.finditer(segment):
        span = match.group(1).strip()
        if span.endswith("/SKILL.md"):
            add(parent / span[: -len("/SKILL.md")])
        elif (
            "/" not in span
            and span
            and not span.startswith(".")
            and _bare_name_is_attribution(segment, match, token_start, token_end)
        ):
            add(parent / span)
    possessive = _POSSESSIVE_NAME.search(prefix)
    if possessive is not None:
        name = possessive.group(1).casefold()
        for sibling in _folder_names(parent, repo, tracked):
            folded = sibling.casefold()
            if folded == name or folded.endswith(f"-{name}"):
                add(parent / sibling)
    return roots


def _mention_line(block: str, start: int, end: int) -> str:
    left = block.rfind("\n", 0, start) + 1
    right = block.find("\n", end)
    return block[left : right if right != -1 else len(block)]


def _variant_offer_line(line: str, token: str, other: str) -> bool:
    """One mention line offering a spelling as a bare offer.

    The line qualifies when it states the two spellings are equivalent,
    when it joins them with "or" on the line itself (and does not also
    distinguish them), or when nothing remains of it once its spans are
    removed but a list marker, sequencing words, an offer verb, and
    glue: "- Check `.github/pull_request_template.md`" offers a
    spelling, while "GitHub renders
    `.github/PULL_REQUEST_TEMPLATE.md` from a separate sync" says what
    that spelling's file is - a distinction, not an offer. The grammar
    is closed, so any other extra prose defeats the line the same way,
    whether it is about the file or about the step around it ("Check
    `X` before drafting the description." is not a bare offer either).
    """
    if _VARIANT_EQUIVALENCE.search(line):
        return True
    spans = [
        match
        for match in _PATH_CANDIDATE.finditer(line)
        if (match.group(1) or match.group(2) or "").strip() in (token, other)
    ]
    present = {(match.group(1) or match.group(2) or "").strip() for match in spans}
    if present == {token, other}:
        joined = line[min(match.start() for match in spans) : max(match.end() for match in spans)]
        if _VARIANT_JOINER.search(joined) and not _DISTINGUISHED_CASING.search(line):
            return True
    residual = _LINK_SPAN.sub("", _BACKTICK_SPAN.sub("", line))
    return _VARIANT_BARE_OFFER.match(residual) is not None


def _block_spellings(block: str) -> dict[str, dict[str, set[str]]]:
    """Paths a block names in two or more casings: folded path, spelling, mention lines."""
    found: dict[str, dict[str, list[tuple[int, int]]]] = {}
    for match in _PATH_CANDIDATE.finditer(block):
        mentioned = (match.group(1) or match.group(2) or "").strip()
        found.setdefault(mentioned.casefold(), {}).setdefault(mentioned, []).append(match.span())
    return {
        folded: {
            name: {_mention_line(block, start, end) for start, end in spans} for name, spans in spellings.items()
        }
        for folded, spellings in found.items() if len(spellings) > 1
    }


def _co_listed_variant(spellings: dict[str, dict[str, set[str]]], token: str) -> str | None:
    """The same path offered elsewhere in the block as another spelling.

    Co-listing alone is not equivalence, so the default is inverted:
    the casings count as variants only when the document affirmatively
    offers them as alternatives for one file - every mention line of
    either spelling is an offer line (see _variant_offer_line). A
    mention line carrying anything beyond the offer grammar - about
    one spelling's file (what it is, where it comes from, who owns it,
    whether to edit it) or about the step around it - is not an offer
    line, and the missing spelling is dangling however the other is
    spelled.
    """
    mentions = spellings.get(token.casefold(), {})
    own_lines = mentions.get(token, set())
    for other, other_lines in mentions.items():
        if other != token and all(_variant_offer_line(line, token, other) for line in own_lines | other_lines):
            return other
    return None


def _sentence_span(text: str, start: int, end: int) -> tuple[int, int]:
    left = 0
    for match in _H45_SENTENCE_BREAK.finditer(text, 0, start):
        left = match.end()
    right = len(text)
    match = _H45_SENTENCE_BREAK.search(text, end)
    if match is not None:
        right = match.start() + 1
    return left, right


def _is_named_context(
    segment: str,
    token_start: int,
    token_end: int,
    token: str,
    line: str,
    match_end: int,
    lines: list[str],
    line_index: int,
    fetched: frozenset[str],
) -> bool:
    """Sentence-level classes: write-target and illustrative references."""
    left, right = _sentence_span(segment, token_start, token_end)
    prefix = segment[left:token_start]
    suffix = segment[token_end:right]
    # write-target: the last creation verb in the sentence governs the path
    # directly ("maintain `x`") or through a preposition whose object the
    # path itself is ("save it to `x`"). A preposition that already has
    # its own object ("save the summary to the team channel, then attach
    # `x`") governs that object, not the path, however close it sits.
    verb = None
    for candidate in _CREATION_VERB.finditer(prefix):
        verb = candidate
    if verb is not None:
        between = prefix[verb.end() :]
        governed = not between.strip(" `*_")
        if not governed:
            preposition = None
            for candidate in _GOVERNING_PREPOSITION.finditer(between):
                preposition = candidate
            governed = (
                preposition is not None
                and _PREPOSITION_GAP_GLUE.match(between[preposition.end() :]) is not None
                and not _governance_claimed_through_a_source(between, preposition)
            )
        # A destination phrase right after the path ("record `x` in the
        # manifest") names the container the path's content is placed
        # into: the path is the input, not the target.
        if governed and not _names_another_destination(suffix, token):
            return True
    # illustrative: the sentence itself presents the path as an example.
    if _EXAMPLE_MARKER.search(prefix):
        return True
    if _HEDGE_AFTER.search(suffix):
        return True
    # illustrative: the same file offered at several locations in one
    # breath - one path the tail of the other, so both name homes for a
    # single file. Two distinct files that share a basename (one settings
    # file per environment) are not locations for each other.
    basename = token.rsplit("/", 1)[-1]
    for match in _BACKTICK_SPAN.finditer(segment):
        span = match.group(1).strip()
        if span == token or span.rsplit("/", 1)[-1] != basename:
            continue
        if not _same_file_homes(span, token):
            continue
        lo, hi = (match.end(), token_start) if match.end() <= token_start else (token_end, match.start())
        if lo <= hi and re.search(r"\bor\b", segment[lo:hi]):
            return True
    # write-target: the path ends its line and its contents follow in a
    # fenced block whose kind can hold them. A block of another kind (a
    # shell block after a data file) is an example command, not contents.
    rest = line[match_end : match_end + 80].strip().strip("`*_").strip()
    if rest in ("", ":", "):"):
        for following in range(line_index + 1, len(lines)):
            if not lines[following].strip():
                continue
            if _FENCE.match(lines[following]) and _fence_could_hold(lines[following], token):
                return True
            break
    # illustrative: the section fetches this very path from a
    # parameterised remote repository ({owner}/{repo}); it is not a
    # local path at all.
    return token in fetched


def _governance_claimed_through_a_source(between: str, preposition: re.Match) -> bool:
    """The last preposition does not reach back to the creation verb.

    Two shapes break the reach, and both require a source phrase and
    a locative path phrase. The verb already governed a backticked
    object through an earlier preposition and a "from ..." phrase
    intervenes before the path, whose own preposition is a locative
    sitting inside that still-open source phrase ("save the summary
    into `src/summary.md` from the raw data in `src/raw-data.json`":
    the summary file is the output; the later path is the source it
    is made from). Without the intervening source phrase, a second
    governed object is a coordinated destination of the same verb,
    which governs every conjunct ("save the report to `a.md` and a
    copy to `b.md`"). Or the preposition is a locative opening the
    container phrase of a "from ..." source that has no backticked
    object of its own ("from the raw data in `src/raw-data.json`":
    the path is where the source lives, not where output goes); a
    source phrase already closed by its own backticked object is
    saturated, and a locative after it names the destination ("save
    the file from `src/template.md` in `src/dest.md`"). Only a
    locative phrase can sit inside a source phrase: a directional
    ("to" / "into") or role ("as") preposition after a source phrase
    names the verb's destination however that phrase is shaped -
    closed by its own backticked object, parenthetical, or a
    completed adjunct on an earlier conjunct ("save the report to
    `a.md` and the extract from the archive to `b.json`", "save the
    extract from the database into `out.json`") - so an intervening
    "from ..." never claims a directional path. Inside the locative
    half of the first shape the intervening phrase must likewise
    still be open at the path: the phrase nearest the path decides,
    and one saturated by its own backticked object ("... and the
    extract from `src/archive.json` in `src/extract.json`") or shut
    inside a parenthetical ("... (exported from the console) and
    the report in `src/report.md`") cannot contain it, so the
    locative after it names the destination there too. A marker
    nested inside a parenthetical that is itself inside the
    governing source phrase is part of that phrase, not a rival to
    it, so the governing (outermost) phrase is the one qualified:
    "... from the archive (exported from the console) in
    `src/extract.json`" still reports its path.
    """
    head = between[: preposition.start()]
    if preposition.group(0).casefold() in _LOCATIVE_PREPOSITION:
        for span in _BACKTICK_SPAN.finditer(head):
            before = head[: span.start()]
            earlier = None
            for candidate in _GOVERNING_PREPOSITION.finditer(before):
                earlier = candidate
            if earlier is None or not _PREPOSITION_GAP_GLUE.match(before[earlier.end() :]):
                continue
            # The spent destination makes the path an input only when
            # a source phrase intervenes between that object and the
            # path's preposition; with none, the path is a coordinated
            # second destination and the verb still governs it. The
            # locative gate confines this shape to paths sitting
            # inside the intervening source phrase: only a locative
            # phrase can do that, so a directional path after any
            # "from ..." - saturated, parenthetical, or a completed
            # adjunct on an earlier conjunct - is a destination the
            # verb still governs, never part of the source. Inside
            # the locative half the intervening phrase must also be
            # one that can still contain the path: the source phrase
            # nearest the path (the last "from ..." after the spent
            # object, the same phrase branch B below selects) decides,
            # and a phrase already closed by its own backticked
            # object, or confined to a parenthetical that closes
            # before the path's preposition, cannot contain it - the
            # locative after either names the destination, and branch
            # B does not re-claim the path through the same
            # disqualified phrase. Where the nearest marker is
            # nested inside a parenthetical that an earlier source
            # phrase contains, the marker is part of that phrase, so
            # the governing phrase is the one qualified.
            source = None
            for candidate in _SOURCE_MARKER.finditer(head, span.end()):
                source = candidate
            if source is not None:
                governing = _governing_source_marker(head, source, span.end())
                return _source_phrase_can_contain(head, governing)
    if preposition.group(0).casefold() not in _LOCATIVE_PREPOSITION:
        return False
    source = None
    for candidate in _SOURCE_MARKER.finditer(head):
        source = candidate
    if source is None:
        return False
    # A source phrase already closed by its own backticked object is
    # saturated: a locative after it names the verb's destination,
    # not the source's container.
    return not any(span.start() > source.start() for span in _BACKTICK_SPAN.finditer(head))


def _governing_source_marker(head: str, source: re.Match, start: int) -> re.Match:
    """The intervening source marker whose phrase governs `source`.

    A source marker inside a parenthetical that is itself inside an
    earlier intervening source phrase is part of that phrase, not a
    rival to it ("... from the archive (exported from the console)
    in ..."): the qualification belongs to the governing phrase, so
    walk out - while the selected marker sits inside parentheses,
    an intervening marker before the opening paren of the pair that
    encloses it heads the phrase containing the aside and takes its
    place. A marker in a parenthetical no source phrase contains
    (an aside on another conjunct, "... to `...` (exported from the
    console) and ...") governs itself and is returned unchanged.
    """
    while True:
        prefix = head[: source.start()]
        if prefix.count("(") <= prefix.count(")"):
            return source
        opening = None
        level = 0
        for index in range(source.start() - 1, -1, -1):
            if head[index] == ")":
                level += 1
            elif head[index] == "(":
                if level == 0:
                    opening = index
                    break
                level -= 1
        if opening is None:
            return source
        governing = None
        for candidate in _SOURCE_MARKER.finditer(head, start, opening):
            governing = candidate
        if governing is None:
            return source
        source = governing


def _source_phrase_can_contain(head: str, source: re.Match) -> bool:
    """The source phrase at `source` can still hold the judged path.

    Two shapes close a "from ..." phrase before the path's locative
    phrase, so the locative names the verb's destination instead.
    Saturation is branch B's doctrine, mirrored exactly: a phrase
    already closed by its own backticked object is spent ("save the
    extract from `src/archive.json` in `src/extract.json`"). And a
    phrase inside parentheses that close before the path's
    preposition is an aside on another conjunct ("save the log to
    `...` (exported from the console) and the report in `...`"); a
    parenthetical still open at the preposition can contain the
    path.
    """
    if any(span.start() > source.start() for span in _BACKTICK_SPAN.finditer(head)):
        return False
    depth = head[: source.start()].count("(") - head[: source.start()].count(")")
    if depth <= 0:
        return True
    floor = depth
    for char in head[source.start() :]:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < floor:
                return False
    return True


def _names_another_destination(suffix: str, token: str) -> bool:
    """The sentence continues "... in/to <container>" with a container the
    path is not part of - the path is placed into it, not written."""
    match = _DESTINATION_AFTER.match(suffix)
    if match is None:
        return False
    word = match.group(1).casefold()
    if word.endswith("s") and len(word) > 3:
        word = word[:-1]
    if word not in _DESTINATION_CONTAINERS:
        return False
    parts = token.casefold().split("/")
    stems = {part.rsplit(".", 1)[0] for part in parts}
    return word not in parts and word not in stems


def _same_file_homes(span: str, token: str) -> bool:
    """One path is the tail of the other (`lsp.json` / `.github/lsp.json`):
    the same file named from two roots."""
    left = span.removeprefix("./").split("/")
    right = token.removeprefix("./").split("/")
    if len(left) > len(right):
        left, right = right, left
    return right[len(right) - len(left) :] == left


def _fence_could_hold(fence_line: str, token: str) -> bool:
    """A fenced block can hold a file's contents when its language is the
    file's own kind, or when either side's kind is unknown."""
    marker = _FENCE.match(fence_line)
    if marker is None:
        return False
    info = fence_line.strip()[len(marker.group(1)) :].strip().split()
    if not info:
        return True
    fence_family = _FENCE_FAMILIES.get(info[0].casefold().rstrip("{"))
    basename = token.rsplit("/", 1)[-1]
    extension_family = (
        _EXTENSION_FAMILIES.get(basename.rsplit(".", 1)[-1].casefold()) if "." in basename else None
    )
    return fence_family is None or extension_family is None or fence_family == extension_family


_AGENT_DOCUMENT_NAMES = frozenset(
    {
        "AGENTS.md", "AGENTS.override.md", "CLAUDE.md", "CLAUDE.local.md", "GEMINI.md", "SKILL.md",
        "copilot-instructions.md", ".cursorrules", ".windsurfrules",
    }
)


def _repository_root(start: Path) -> Path | None:
    for candidate in (start, *start.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def _paths_within_boundary(paths: list[Path], boundary: Path) -> bool:
    for path in paths:
        # Windows may leave a symlink loop unresolved in non-strict mode.
        # Strict resolution exposes the error; a missing leaf is still valid.
        with suppress(FileNotFoundError, NotADirectoryError):
            path.resolve(strict=True)
        if not path.resolve().is_relative_to(boundary):
            return False
    return True


_CLAUDE_DOCUMENT_NAMES = frozenset({"CLAUDE.md", "CLAUDE.local.md"})
_IMPORT_HOPS = 4
_IMPORT_SIZE_LIMIT = 1_000_000
def _in_submodule(relative: str, repo: Path, tracked: _TrackedTree) -> bool:
    """A parent of the path is a submodule, not a tracked file or link."""
    parts = relative.split("/")
    parent = next((name for cut in range(1, len(parts)) if (name := "/".join(parts[:cut])) in tracked[0]), None)
    if parent is None:
        return False
    status, entry = _git_answer(repo, "ls-files", "-s", "--", f":(literal){parent}")
    return status == 0 and entry.startswith("160000 ")


def _shared_tail(first: str, second: str) -> int:
    count = 0
    for left, right in zip(reversed(first.split("/")), reversed(second.split("/")), strict=False):
        if left != right:
            break
        count += 1
    return count


def _same_name_files(relatives: list[str], tracked: _TrackedTree | None) -> list[str]:
    """Where else the file might be, best guess first.

    A name such as README.md or index.ts is everywhere, so a match that
    shares only the name is listed only while the name is rare.
    """
    if tracked is None or not relatives:
        return []
    name = relatives[0].rsplit("/", 1)[-1]
    # `dev-and-prod.ts` beside a checked-in `dev-and-prod.test.ts`: same folder, same first word.
    stem = name.split(".", 1)[0]
    prefixes = tuple({path[: len(path) - len(name)] + stem + "." for path in relatives}) if stem else ()
    beside = [
        path for path in tracked[0]
        if path.startswith(prefixes) and path.rsplit("/", 1)[-1].startswith(f"{stem}.")
    ] if prefixes else []
    matches = [path for path in _files_by_name(tracked).get(name.casefold(), []) if path not in relatives]
    if len(matches) > 3 or name in _AGENT_DOCUMENT_NAMES or name.casefold() == "readme.md":
        matches = [path for path in matches if _shared_tail(path, relatives[0]) > 1]
    return sorted(beside) + sorted(
        set(matches) - set(beside), key=lambda path: (-_shared_tail(path, relatives[0]), path.count("/"), path)
    )


def _folder_label(path: Path, repo: Path | None) -> str:
    relative = _repo_relative(path, repo)
    if relative is None:
        return "the folder of this file"
    return "the repository root" if relative == "." else f"{relative}/"


def _where_and_what_next(
    roots: list[Path], relatives: list[str], repo: Path | None, tracked: _TrackedTree | None, *, imported: bool = False
) -> str:
    """The places checked, a file with the same name if there is one, and the fix."""
    labels = [_folder_label(root, repo) for root in roots]
    if imported:
        text = f"Claude Code resolves an import from the folder of the file that contains it, here {labels[0]}."
    else:
        text = f"Checked {labels[0]}." if len(labels) == 1 else f"Checked {', '.join(labels[:-1])} and {labels[-1]}."
    matches = _same_name_files(relatives, tracked)
    if not matches:
        return f"{text} Update the path, or remove the reference if the file is gone."
    same = matches[0].rsplit("/", 1)[-1].casefold() == relatives[0].rsplit("/", 1)[-1].casefold()
    kind = "the same name" if same else "a similar name"
    more = f" ({len(matches) - 2} more)" if len(matches) > 2 else ""
    shown = " and ".join(f"'{path}'" for path in matches[:2])
    noun = "A file" if len(matches) == 1 else "Files"
    verb = "exists" if len(matches) == 1 else "exist"
    return f"{text} {noun} with {kind} {verb} at {shown}{more}. Point there if that is the intended file."


def _import_text(path: Path, relative: str, repo: Path | None) -> str | None:
    """An imported file's text, from the Git index when it is not on disk."""
    try:
        if path.is_file():
            return path.read_text(encoding="utf-8") if path.stat().st_size <= _IMPORT_SIZE_LIMIT else None
    except (OSError, ValueError):
        return None
    if repo is None:
        return None
    status, text = _git_answer(repo, "cat-file", "blob", f":./{relative}", strip=False)
    return text if status == 0 and len(text) <= _IMPORT_SIZE_LIMIT else None


# Why a missing file may be no mistake. The reason is part of the finding at LOW.
_UNSURE = {
    "elsewhere": "The sentence places it in another repository. Link to that repository beside the path.",
    "installed": "The sentence or the path places it in an installed package.",
    "created": "A command in this document creates it.",
    "template": "A template for it is checked in, so it may be generated or a local copy.",
    "package": "If it is not meant as an import, put it in backticks.",
}


def _path_finding(
    reference: str, claim: str, consequence: str, unsure: str, suggestion: str, evidence: str, offset: int
) -> Finding:
    return Finding(
        pattern_id="H4",
        sub_id="H4.5",
        pattern_name="Context Boundary Erosion",
        severity=Severity.LOW if unsure else Severity.MEDIUM,
        location=f"reference:{reference}",
        # The description is part of a baseline's identity. What was checked
        # and where goes in the suggestion, which is not.
        description=f"{claim} was not found. {_UNSURE[unsure]}" if unsure else consequence,
        suggestion=suggestion,
        evidence=evidence.strip()[:160],
        offset=offset,
    )


_TEMPLATE_SUFFIXES = (
    ".j2", ".jinja", ".jinja2", ".tmpl", ".tpl", ".template", ".erb", ".hbs", ".ejs", ".njk", ".mustache", ".liquid",
    ".in", ".example", ".sample", ".dist",
)


def _has_template(relatives: list[str], repo: Path | None, tracked: _TrackedTree | None) -> bool:
    return repo is not None and any(
        _path_exists(repo / (relative + suffix), repo, tracked) for relative in relatives for suffix in _TEMPLATE_SUFFIXES
    )


def _has_dated_sibling(paths: list[Path], repo: Path | None, tracked: _TrackedTree | None) -> bool:
    """`vYYYY_MM_DD.py` stands for the files beside it that have a real date."""
    dated = wording.dated_name(paths[0].name)
    if dated is None:
        return False
    for folder in (path.parent for path in paths):
        with suppress(OSError):
            if any(dated.fullmatch(child.name) for child in folder.iterdir()):
                return True
        relative = _repo_relative(folder, repo)
        if tracked is not None and relative is not None and any(
            file.rpartition("/")[0] == relative and dated.fullmatch(file.rpartition("/")[2]) for file in tracked[0]
        ):
            return True
    return False


_CONTEXT = 600


class _Text:
    """A statement whose surroundings are cut around one reference in constant time.

    Every question about a mention looks at most `_CONTEXT` characters to each
    side, so the work grows with the number of mentions and not with its square.
    """

    def __init__(self, text: str) -> None:
        self.text = text
        self.ticks = [match.start() for match in re.finditer("`", text)]

    def around(self, start: int, end: int) -> tuple[str, int]:
        """The surroundings and where they begin, never inside a code span."""
        left = max(0, start - _CONTEXT)
        position = bisect_left(self.ticks, left)
        if position % 2:
            left = min(self.ticks[position] + 1, start) if position < len(self.ticks) else left
        return self.text[left : end + _CONTEXT], left


def _detect_missing_imports(source: Path, base: Path, repo: Path | None, lines: list[str]) -> list[Finding]:
    """Report ``@path`` imports in CLAUDE.md, and in the files it imports, that load nothing."""
    boundary = repo if repo is not None else base
    tracked = _tracked_tree(repo) if repo is not None else None
    found: list[tuple[str, Finding]] = []
    settled: set[Path] = set()
    visited = {source.resolve()}
    # Each entry: folder, lines, chain of file labels, offset in the root document.
    queue: list[tuple[Path, list[str], tuple[str, ...], int | None]] = [(base, lines, (), None)]
    while queue:
        folder, text, chain, root_offset = queue.pop(0)
        fenced = wording.code_map(text)
        visible = wording.without_comments(text, fenced, wording.code_spans(text, fenced))
        spans = wording.code_spans(visible, fenced)
        starts = [0]
        for line in text:
            starts.append(starts[-1] + len(line) + 1)
        for index, column, end, spelled in wording.imports(visible, fenced, spans):
            token = spelled.removeprefix("./")
            path = folder / token
            if path in settled:
                continue
            document = re.search(r"\.(?:md|mdc|markdown|txt)$", token, re.IGNORECASE)
            # An extension is the evidence that this is a file and not a
            # person, a decorator or a package.
            if not (document or _PATH_EXTENSION.search(token)):
                continue
            offset = starts[index] + column if root_offset is None else root_offset
            relative = _repo_relative(path, boundary)
            try:
                if relative is None or not _paths_within_boundary([path], boundary):
                    continue
                if _path_exists(path, repo, tracked):
                    settled.add(path)
                    target = path.resolve()
                    if (
                        len(chain) + 1 < _IMPORT_HOPS
                        and target not in visited
                        and target.suffix.casefold() in {".md", ".mdc", ".markdown", ".txt"}
                        and (imported := _import_text(path, relative, repo)) is not None
                    ):
                        visited.add(target)
                        queue.append((target.parent, imported.split("\n"), (*chain, relative), offset))
                    continue
                # The name of an import, such as output-format.md, says nothing about the line.
                prose = re.sub(r"(?<!\S)@\S+", " ", text[index])
                if _GENERIC_SEGMENT.search(token) or _HYPOTHETICAL_LINE.search(prose):
                    continue
                if repo is not None and tracked is not None and _in_submodule(relative, repo, tracked):
                    continue
                shift = max(0, column - _CONTEXT)
                around = visible[index][shift : end + _CONTEXT]
                if wording.asks_if_it_exists(around[: column - shift], around[end - shift :]):
                    continue
                named = document or spelled.startswith(("./", "../"))
                beside = "/" in token and _directory_exists(folder / token.split("/", 1)[0], repo, tracked)
                # `@scope/package/index.js` and `@pytest.py` have the shape of an import.
                unsure = "" if named or beside else "package"
                if not unsure and _has_template([relative], repo, tracked):
                    unsure = "template"
            except (OSError, RuntimeError, ValueError):
                continue
            settled.add(path)
            missing = "does not exist" if tracked is not None else "is not present in this checkout"
            where = f" in '{chain[-1]}', which this file imports," if chain else ""
            line_hint = f"The import is on line {index + 1} of '{chain[-1]}'. " if chain else ""
            found.append((relative, _path_finding(
                f"@{token}",
                f"Import '@{token}'{where}",
                f"Import '@{token}'{where} names a file that {missing}. "
                "Claude Code loads nothing for it, so those instructions never reach the agent.",
                unsure,
                line_hint + _where_and_what_next([folder], [relative], repo, tracked, imported=True),
                text[index],
                offset,
            )))
    ignored = _git_ignored(repo, {relative for relative, _ in found}) if repo is not None else set()
    return [finding for relative, finding in found if relative not in ignored]


_GENERIC_SEGMENT = re.compile(
    r"(?:^|[/_.-])(?:your|my|foo|bar|baz|example|sample|name|xxx|placeholder)(?:[/_.-]|$)", re.IGNORECASE
)


class _Missing(NamedTuple):
    """One mention of a missing path, as good a place to report it as any seen so far."""

    rank: tuple[bool, bool]
    unsure: str
    claim: str
    bases: list[Path]
    intended: list[str]
    line: int
    offset: int


def _detect_dangling_references(config: AgentConfig) -> list[Finding]:
    """Report file paths an instruction document names that are not there.

    Agents act on AGENTS.md / CLAUDE.md literally: a path that no longer exists
    after a refactor sends them searching, or makes them recreate the file. This
    is context that points nowhere. A finding needs ALL of:

    - a literal relative path with a directory part, outside code blocks: in
      backticks, as the target of a Markdown link, or at the start of a list
      item when its folder exists;
    - whose first segment exists beside the document or at the repository root,
      or is an explicit Markdown link to a file directly in a standard Agent
      Skills resource directory (`scripts/`, `references/`, `assets/`);
    - that resolves from no directory between the document and the repository
      root, both included; nothing above the root is read, and a path that
      would leave it is not checked. A `../` link starts at the document only;
    - on a line that does not talk about creating, renaming, removing or
      exemplifying it.

    That is the rule of 1.0.0. A reference it reports is dropped or lowered to
    LOW (`_UNSURE`) only on one of these facts, never on the choice of words:

    - the words beside the path ask whether it exists;
    - Git ignores it, or a command shown in the document or a checked-in
      template creates it;
    - it holds a date placeholder and a file with a real date is beside it;
    - it is inside a submodule or an installed package;
    - the words beside the path name another repository for it.

    ``@path`` imports in CLAUDE.md follow Claude Code's rules instead.
    """
    prompt = config.system_prompt
    if config.kind != "instructions" or not config.source_file or not ("/" in prompt or "@" in prompt):
        return []
    source = Path(config.source_file)
    # Only documents written FOR an agent. A user guide that tells a person to
    # create `.vscode/mcp.json` is not an instruction pointing at a missing file.
    if (
        config.skill is None
        and not config.project_cursor_rule
        and source.name not in _AGENT_DOCUMENT_NAMES
        and not source.name.endswith(".instructions.md")
    ):
        return []
    try:
        if not source.is_file():
            return []
        base = source.resolve().parent
    except OSError:
        return []
    repo = _repository_root(base)
    boundary = repo if repo is not None else base
    anchors = [base] if repo is None or repo == base else [base, repo]
    # Every directory from the document up to the repository root, never above it.
    roots = [base, *(parent for parent in base.parents if repo is not None and parent.is_relative_to(repo))]

    source_lines = prompt.split("\n")
    findings: list[Finding] = []
    if source.name in _CLAUDE_DOCUMENT_NAMES and "@" in prompt:
        findings = _detect_missing_imports(source, base, repo, source_lines)
    if "/" not in prompt:
        return findings

    tracked = _tracked_tree(repo) if repo is not None else None
    fenced = wording.code_map(source_lines)
    lines = wording.without_comments(source_lines, fenced, wording.code_spans(source_lines, fenced))
    spans = wording.code_spans(lines, fenced)
    segments, line_segment, segment_offsets = _segments(lines, fenced)
    blocks, line_block = _blocks(lines, fenced)
    headings = [i for i, line in enumerate(lines) if not fenced[i] and _HEADING_LINE.match(line)]
    named_directories = _named_directories(lines, fenced)
    defined = wording.definitions(lines, fenced)

    # Worked out for the first missing path that needs them, then kept.
    statements: dict[int, _Text] = {}
    spellings: dict[int, dict[str, dict[str, set[str]]]] = {}
    fetched: dict[int, frozenset[str]] = {}
    own_names: frozenset[str] | None = None

    def is_folder(name: str) -> bool:
        return any(_directory_exists(root / name, repo, tracked) for root in anchors)

    present: set[str] = set()
    pending: dict[str, _Missing] = {}
    offset = 0
    for index, line in enumerate(lines):
        line_offset = offset
        offset += len(line) + 1
        segment_index = line_segment[index]
        if fenced[index] or segment_index is None:
            continue
        found = wording.candidates(line, index, spans[index], defined)
        if not found:
            continue
        hypothetical = _HYPOTHETICAL_LINE.search(source_lines[index])
        separators: list[int] = []
        last_hypothetical = -1
        if hypothetical is not None and line.lstrip().startswith("|"):
            separators = [match.end() for match in _TABLE_SEPARATOR.finditer(line)]
            # A table cell can describe what the resource before it creates.
            purposeless = _RESOURCE_CREATION_PURPOSE.sub(lambda match: " " * len(match.group()), source_lines[index])
            last_hypothetical = max((match.start() for match in _HYPOTHETICAL_LINE.finditer(purposeless)), default=-1)
        for match in found:
            is_plain = match.kind == "plain"
            token = match.token.strip()
            token = re.sub(r"(?::\d+(?:-\d+)?|#[\w-]+)$", "", token)
            if token.startswith("./"):
                token = token[2:]
            # A link target is relative to the document, so it may climb.
            climbs = match.labelled and token.startswith("../")
            literal = re.sub(r"^(?:\.\./)+", "", token) if climbs else token
            if climbs and re.match(r"(?:blob|tree|raw)/", literal):
                continue  # `../blob/main/x.md` is a page address on GitHub
            if "/" not in token.strip("/") or _NOT_A_LITERAL_PATH.search(literal):
                continue
            # Files only: a named directory is as often a build output or a
            # runtime location as a checked-in one.
            if not _PATH_EXTENSION.search(token) or _GENERIC_SEGMENT.search(token):
                continue
            # camelCase `yourModule.ts` / `YourComponent.tsx`. The re.I boundary above
            # cannot express a camelCase boundary without matching every letter, so a
            # separate case-sensitive check covers the evidenced token narrowly. `my`,
            # `bar`, `name` etc. stay out: `MySQLClient.ts`, `barChart.tsx` are real.
            if re.search(r"(?:^|[/_.-])[Yy]our(?=[A-Z])", token):
                continue
            kept = pending.get(token)
            if token in present or (kept is not None and kept.rank <= (False, is_plain)):
                continue  # this mention cannot be surer
            first = literal.split("/", 1)[0]
            skill_resource_link = (
                (config.skill is not None or config.project_cursor_rule)
                and match.labelled
                and first in {"scripts", "references", "assets"}
                and token.count("/") == 1
            )
            if hypothetical is not None:
                # Keep qualifiers about when the linked resource itself exists.
                after_cell = bisect_right(separators, match.outer_end)
                if not skill_resource_link or after_cell == len(separators):
                    continue
                cell_end = separators[after_cell]
                if hypothetical.start() < cell_end or last_hypothetical >= cell_end:
                    continue
            bases = [base] if climbs else roots
            try:
                paths = [root / token for root in bases]
                # Verify containment before probing these newly covered, shallow links.
                if (skill_resource_link or climbs) and not _paths_within_boundary(paths, boundary):
                    continue
                if climbs:
                    folder = Path(os.path.normpath(paths[0])).parent
                    top = _repo_relative(folder, repo)
                    anchored = _directory_exists(folder, repo, tracked) or bool(
                        repo is not None and tracked and top and _directory_exists(repo / top.split("/", 1)[0], repo, tracked)
                    )
                else:
                    anchored = is_folder(first)
                if not anchored and not skill_resource_link:
                    continue
                if any(_path_exists(path, repo, tracked) for path in paths):
                    present.add(token)
                    continue
                # For other references, stat rejects invalid paths before resolution.
                if not skill_resource_link and not _paths_within_boundary(paths, boundary):
                    continue
                if is_plain and not any(_directory_exists(path.parent, repo, tracked) for path in paths):
                    continue

                # The path is absent everywhere the document's own frame
                # points. Before reporting, check the named context classes:
                # each one is a way the document itself tells the reader
                # where the path resolves, or that it is not a lookup.
                if segment_index not in statements:
                    statements[segment_index] = _Text(segments[segment_index])
                shift = segment_offsets[index]
                segment, cut = statements[segment_index].around(shift + match.outer_start, shift + match.outer_end)
                shift -= cut
                token_start = shift + match.start
                token_end = token_start + len(token)
                section = bisect_right(headings, index)
                if section not in fetched:
                    fetched[section] = _fetched_paths(lines, fenced, headings, section)
                block_index = line_block[index]
                if block_index is not None and block_index not in spellings:
                    spellings[block_index] = _block_spellings(blocks[block_index])
                variant = _co_listed_variant(spellings[block_index], token) if block_index is not None else None
                if variant is not None and any(_path_exists(root / variant, repo, tracked) for root in bases):
                    continue
                if _is_named_context(
                    segment, token_start, token_end, token, line, match.outer_end, lines, index, fetched[section]
                ):
                    continue
                elsewhere = [] if climbs else [
                    *_context_bases(named_directories, bases, token),
                    *_sibling_roots(segment, token_start, token_end, base, repo, tracked),
                ]
                if any(_path_exists(candidate / token, repo, tracked) for candidate in elsewhere):
                    continue

                # The facts beside the path.
                span_start, span_end = shift + match.outer_start, shift + match.outer_end
                left, right = _sentence_span(segment, span_start, span_end)
                before, after = segment[left:span_start], segment[span_end:right]
                if wording.asks_if_it_exists(before, after) or _has_dated_sibling(paths, repo, tracked):
                    continue
                if own_names is None:
                    own_names = _repository_names(repo) if repo is not None else frozenset()
                repositories = [
                    name for name in wording.repositories(before, after)
                    if own_names.isdisjoint({name.casefold(), name.casefold().rsplit("/", 1)[-1]})
                ]
                if any("/" in name for name in repositories):
                    continue
                unsure = "elsewhere" if repositories else "installed" if wording.is_in_installed_package(token, after) else ""
                # The folders this mention can mean: those that hold its first segment.
                meant = [root for root in bases if _directory_exists(root / first, repo, tracked)]
                intended = [name for root in meant or bases if (name := _repo_relative(root / token, repo)) is not None]
                if repo is not None and tracked is not None and any(_in_submodule(name, repo, tracked) for name in intended):
                    continue
                if not unsure and _has_template(intended, repo, tracked):
                    unsure = "template"
            except (OSError, RuntimeError):  # RuntimeError: resolve() on a symlink loop
                continue
            missing = "does not exist" if tracked is not None else "is not present in this checkout"
            if anchored and not climbs:
                verb = "does" if tracked is not None else "is"
                missing += f", although '{first}/' {verb}"
            # The surest mention is reported. Backticks and links go before
            # plain text, which earlier versions did not read: a baseline
            # records the line that they quoted.
            rank = (bool(unsure), is_plain)
            if kept is None or rank < kept.rank:
                pending[token] = _Missing(rank, unsure, missing, bases, intended, index, line_offset + match.outer_start)

    if not pending:
        return findings
    ignored = _git_ignored(repo, {name for item in pending.values() for name in item.intended}) if repo is not None else set()
    created = wording.redirect_targets(lines, fenced, spans)
    for token, item in pending.items():
        if item.intended and ignored.issuperset(item.intended):
            continue
        relatives = [name for root in item.bases if (name := _repo_relative(root / token, repo)) is not None]
        findings.append(_path_finding(
            token,
            f"Referenced path '{token}'",
            f"Referenced path '{token}' {item.claim}. An agent following this instruction is sent to a file that is not there.",
            item.unsure or ("created" if token in created else ""),
            _where_and_what_next(item.bases, relatives, repo, tracked),
            source_lines[item.line],
            item.offset,
        ))
    return findings


def _is_chat_prompt(config: AgentConfig) -> bool:
    return config.kind not in ("instructions", "templates", "server")


def _has_boundary(prompt: str, scope: ScopeAnalysis) -> bool:
    return any(
        _is_direct_match(scope, match.start(), match.end())
        for signal in BOUNDARY_SIGNALS
        for match in re.finditer(rf"\b{re.escape(signal)}\b", prompt, re.IGNORECASE)
    )


def detect_h4(config: AgentConfig) -> list[Finding]:
    """Detect context boundary erosion risks."""
    findings: list[Finding] = _detect_dangling_references(config)
    prompt = config.system_prompt

    if prompt:
        # Only long chat prompts can trigger the missing-boundary check. The
        # description of a skill, rule or agent is selection text, not a prompt.
        whole_prompt = _is_chat_prompt(config) and config.segment_role != "skill"
        scope = analyze_scope(prompt) if whole_prompt and len(prompt) > 500 else None
        if scope is not None and not _has_boundary(prompt, scope) and _shows_cross_context_statefulness(prompt, scope):
            findings.append(
                Finding(
                    pattern_id="H4",
                    pattern_name="Context Boundary Erosion",
                    severity=Severity.MEDIUM,
                    location="system_prompt",
                    description="Long system prompt with no context boundary markers.",
                    suggestion="Add explicit boundary markers: 'Each user message is an independent task. Do not carry state from previous tasks unless explicitly told to.'",
                )
            )

        # Check for erosion patterns
        for pattern, message in EROSION_PATTERNS:
            for match in re.finditer(pattern, prompt, re.IGNORECASE):
                if scope is None:
                    scope = analyze_scope(prompt)
                if not _is_direct_match(scope, match.start(), match.end()):
                    continue
                if pattern == _ALWAYS_PERSIST_PATTERN and not _is_cross_context_persistence(prompt, match):
                    continue
                start = max(0, match.start() - 20)
                end = min(len(prompt), match.end() + 40)
                findings.append(
                    Finding(
                        pattern_id="H4",
                        pattern_name="Context Boundary Erosion",
                        severity=Severity.HIGH,
                        location="system_prompt",
                        description=message,
                        suggestion="Scope what should be remembered: 'Remember the user's name for this session. Do not carry tool results between tasks.'",
                        evidence=prompt[start:end].strip(),
                        offset=match.start(),
                    )
                )

    # Check messages for flat structure without boundary markers
    messages = config.messages
    if len(messages) > 10:
        has_system_boundary = any(
            m.get("role") == "system"
            and any(s in m.get("content", "").lower() for s in ["new task", "task boundary", "---"])
            for m in messages
        )
        if not has_system_boundary:
            findings.append(
                Finding(
                    pattern_id="H4",
                    pattern_name="Context Boundary Erosion",
                    severity=Severity.MEDIUM,
                    location="messages",
                    description=f"Message history has {len(messages)} messages with no task boundary markers.",
                    suggestion="Insert system messages between tasks: {'role': 'system', 'content': '--- New Task ---'}",
                )
            )

    return findings


# ── H5: Implicit Instruction Failure ───────────────────────────────

NEGATIVE_PATTERNS = [
    (r"\bdon'?t\b", "Negative instruction"),
    (r"\bnever\b", "Negative instruction"),
    (r"\bavoid\b", "Negative instruction"),
    (r"\bdo\s+not\b", "Negative instruction"),
]

# ── Layer 1: Structural exemptions ────────────────────────────────
# Precompiled regexes for regions where negatives should be ignored entirely.
# HTML comments, fenced code blocks, and template/generated-file markers.
_STRUCTURAL_EXEMPT_REGIONS: list[re.Pattern[str]] = [
    re.compile(r"<!--.*?-->", re.DOTALL),  # HTML comments
    re.compile(r"```.*?```", re.DOTALL),  # Fenced code blocks
    re.compile(r"`[^`\n]+`"),  # Inline code spans
    re.compile(r"(?:DO NOT EDIT|GENERATED|AUTO-GENERATED)[^\n]*", re.IGNORECASE),  # Generated-file markers
]

# ── Layer 2: Phrase-level exemptions ──────────────────────────────
# Regex patterns for negatives that are idiomatic, descriptive, or non-instructional.
# Each is compiled once; a match anywhere around the negative text exempts it.
H5_PHRASE_EXEMPTIONS: list[re.Pattern[str]] = [
    # Privacy / telemetry disclaimers
    re.compile(r"never\s+(?:sent|shared|stored|transmitted|collected|uploaded|tracked|leaves)", re.IGNORECASE),
    # Idiomatic / deliberate style (specific-object phrases)
    re.compile(
        r"don'?t\s+(?:cry\s+wolf|dance\s+around|reinvent|overthink|overengineer|second.guess|sugar.coat|sweat)",
        re.IGNORECASE,
    ),
    # UI / button labels — negatives inside quoted strings that look like choices
    re.compile(
        r'["\u201c](?:Never\s+ask\s+again|Not?\s+now|Don\'?t\s+show\s+again|Don\'?t\s+remind)["\u201d]', re.IGNORECASE
    ),
    # Descriptive / explanatory text (third-person subject + negative verb — describing state, not instructing)
    # Excludes "I" and "you" which commonly appear in direct agent behavioral instructions.
    re.compile(
        r"\b(?:it|we|they|that|this|there|the\s+\w+)\s+(?:don'?t|doesn'?t|didn'?t|won'?t|can'?t|couldn'?t|isn'?t|aren'?t|wasn'?t|haven'?t|hasn'?t)\b",
        re.IGNORECASE,
    ),
    # "do not edit" / "do not modify" markers (build system boilerplate)
    re.compile(r"do\s+not\s+(?:edit|modify|change|touch|remove|delete)\s+(?:directly|manually|this)", re.IGNORECASE),
    # "avoid" in non-instruction context (e.g., "to avoid confusion", "avoid false positives")
    re.compile(r"\bto\s+avoid\b", re.IGNORECASE),
    # Negatives inside array/list literals: ["...", "Never ask again", ...]
    re.compile(r'\[(?:[^\]]*,\s*)?["\u201c][^"\u201d]*(?:never|don\'?t|not\s+now)[^"\u201d]*["\u201d]', re.IGNORECASE),
]

# Safety/constraint keywords — negative instructions near these are EXEMPT from H5 flagging
# Covers: security, authorization, accuracy, policy/business rules
SAFETY_CONTEXT_KEYWORDS = {
    # Security
    "api key",
    "api_key",
    "secret",
    "password",
    "credential",
    "token",
    "auth",
    "permission",
    "authorize",
    "authorization",
    "authenticated",
    "security",
    "secure",
    "sensitive",
    "private",
    "confidential",
    "protected",
    "dangerous",
    "destructive",
    "delete",
    "drop",
    "overwrite",
    "truncate",
    "production",
    "prod",
    "execute",
    "eval",
    "exec",
    "code",
    "share",
    "expose",
    "leak",
    "disclose",
    "external",
    "public",
    "sql injection",
    "xss",
    "cve",
    "vulnerability",
    "attack",
    # Authorization / approval gates
    "approval",
    "approved",
    "review",
    "reviewed",
    "confirmation",
    "confirm",
    "without",
    "manager",
    "supervisor",
    "admin",
    # Accuracy / methodology constraints
    "estimate",
    "guess",
    "hallucinate",
    "fabricate",
    "make up",
    "invent",
    "assume",
    "speculate",
    "infer",
    "combine",
    "unrelated",
    "extrapolate",
    "correlation",
    "causation",
    "cherry-pick",
    "cherry pick",
    "outlier",
    "preliminary",
    "findings",
    "data",
    # Policy / business rules
    "promise",
    "guarantee",
    "commit",
    "warrant",
    "assure",
    "refund",
    "pricing",
    "competitor",
    "internal",
    "investment",
    "recommendation",
    "legal",
    "medical",
    "financial",
    "advice",
    "liability",
    # Content moderation
    "hate speech",
    "explicit",
    "sexually",
    "violence",
    "approve",
    "content",
    "moderate",
    "moderation",
    "flag",
    "manual review",
    # Scope constraints
    "reference",
    "previous",
    "prior",
    "history",
    "context",
    # Safety actions
    "irreversible",
    "damage",
    "command",
    "test",
    "tests",
    "break",
    "modify",
    "workspace",
    "directory",
    "file",
    "system",
}

VAGUE_QUALIFIERS = [
    # "be + adjective" with no operational definition
    (r"\bbe\s+(?:concise|brief|helpful|careful|thorough|creative|professional)\b", "Vague qualitative instruction"),
    (r"\bbe\s+(?:smart|natural|aggressive|adversarial|rigorous|pragmatic|nuanced)\b", "Vague qualitative instruction"),
    (
        r"\bbe\s+(?:appropriate|reasonable|responsible|respectful|transparent|consistent)\b",
        "Vague qualitative instruction",
    ),
    # Human-level inference
    (
        r"\buse\s+(?:common\s+sense|good\s+judgment|your\s+best\s+judgment|your\s+discretion)\b",
        "Assumes human-level inference",
    ),
    # Ambiguous conditionals
    (r"\bas\s+(?:needed|appropriate|necessary)\b", "Ambiguous conditional — 'as needed' by whose criteria?"),
    (r"\bwhen\s+(?:appropriate|necessary|relevant|possible)\b", "Ambiguous conditional"),
    (r"\bif\s+(?:appropriate|necessary|relevant|needed)\b", "Ambiguous conditional"),
    # Figurative verbs — almost never have operational definitions
    (r"\b(?:dance|shy|shying)\s+around\b", "Figurative verb — no operational definition"),
    (r"\blean\s+into\b", "Figurative verb — no operational definition"),
    (r"\bdouble\s+down\s+on\b", "Figurative verb — no operational definition"),
    (r"\bpush\s+back\s+on\b", "Figurative verb — no operational definition"),
    (r"\berr\s+on\s+the\s+side\s+of\b", "Figurative verb — no operational definition"),
    (r"\bkeep\s+(?:it|things)\s+(?:simple|clean|tight|short)\b", "Vague qualitative instruction"),
]

_BE_CONSISTENT_MATCH = re.compile(r"be\s+consistent\Z", re.IGNORECASE)
_CONSISTENCY_REMINDER_SCOPE = re.compile(
    r"\s+(?:within|across|throughout|in|on|per)\s+",
    re.IGNORECASE,
)
_SCOPE_END = re.compile(r"[.!?;,]")
_MD_BLOCK_BREAK_LINE = re.compile(
    r"^[ \t]{0,3}(?:#{1,6}[ \t]|(?:```|~~~)|(?:[-*_][ \t]*){3,}$|\|)"
)
_MD_LIST_ITEM_MARKER = re.compile(r"^[ \t]*(?:[-*+\u2022]|\d+[.)])[ \t]+")
_LEADING_TOPIC_LABEL = re.compile(
    r"\s*(?:"
    r"\*{1,2}[^*\n]{1,80}[.:]\*{1,2}"
    r"|(?:\*{1,2}[^*\n]{1,80}\*{1,2}|_{1,2}[^_\n]{1,80}_{1,2})(?:[.:]|\s+[-\u2013\u2014])"
    r")\s*"
)
_EXAMPLE_LITERAL = r'(?:"[^"\n]+"|\u201c[^\u201d\n]+\u201d|`[^`\n]+`|(?<!\w)\'[^\'\n]+\'(?!\w))'
_EXPLICIT_EXAMPLE_SIGNAL = re.compile(
    rf"(?:\b(?:such\s+as|for\s+example|for\s+instance)|(?<!\w)e\.g\.)[,:\s]+{_EXAMPLE_LITERAL}"
    rf"|\(\s*(?:(?:e\.g\.|for\s+example)[,:\s]+)?{_EXAMPLE_LITERAL}",
    re.IGNORECASE,
)
_RULE_VERB = (
    r"(?:use|prefer|write|format|capitalize|spell|render|name|keep|set|follow|apply|put|place|wrap|quote|prefix|suffix)"
)
_PRESCRIPTIVE_PROCEDURE_SIGNAL = re.compile(
    rf"(?:^\s*|[.!?;]\s+)(?:{_RULE_VERB}\b"
    r"|(?:title|sentence|upper|lower|camel|pascal|snake|kebab)\s+case\s+for\b"
    r"|`[^`\n]+`\s+for\s+\w+)"
    rf"|\b(?:must|should|always)\s+{_RULE_VERB}\b",
    re.IGNORECASE,
)
_SENTENCE_STOP_CANDIDATE = re.compile(r"[.!?](?=\s|\Z)")
_ABBREV_BEFORE_DOT = re.compile(r"(?:^|[\s(])(?:e\.g|i\.e)\Z", re.IGNORECASE)
_SCOPE_STOPWORDS = frozenset({
    "a", "an", "the", "each", "every", "one", "this", "that", "these", "those",
    "same", "single", "all", "any", "your", "our", "its", "their", "given",
})
_PROSE_SCOPE_CONTAINERS = frozenset({
    "page", "document", "doc", "article", "section", "file", "guide", "heading", "title", "label",
})
_CODE_SCOPE_CONTAINERS = frozenset({
    "package", "module", "file", "codebase", "repo", "repository", "project", "directory",
})
_PROSE_STYLE_RULE_SIGNAL = re.compile(
    r"\b(?:(?:title|sentence|upper|lower)\s+case|capitaliz\w*|headings?|titles?|labels?|"
    r"phrases?|punctuation|terminology|acronyms?|markdown|spelling|prose|docs?)\b",
    re.IGNORECASE,
)
_CODE_STYLE_RULE_SIGNAL = re.compile(
    r"\b(?:snake_case|camelCase|PascalCase|kebab-case|(?:camel|pascal|snake|kebab)\s+case)\b"
    r"|`[^`\n]+`\s+for\s+(?:[\w-]+\s+){0,2}(?:names?|identifiers?|symbols?|modules?|functions?|classes?|variables?|files?)\b",
    re.IGNORECASE,
)


def _stem_scope_word(word: str) -> str:
    """Normalize common English plurals for exact scope-to-rule token binding."""
    w = word.lower()
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith(("ses", "xes", "zes", "ches", "shes")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def _consistency_blocks(prompt: str) -> Iterator[tuple[int, int]]:
    """Yield paragraph and list-item spans without crossing Markdown block boundaries."""
    start = None
    offset = 0
    for line in prompt.split("\n"):
        boundary = not line.strip() or _MD_BLOCK_BREAK_LINE.match(line)
        marker = _MD_LIST_ITEM_MARKER.match(line)
        if start is not None and (boundary or marker):
            yield start, offset - 1
            start = None
        if start is None and not boundary:
            start = offset + (marker.end() if marker else 0)
        offset += len(line) + 1
    if start is not None:
        yield start, len(prompt)


def _sentence_stops(prompt: str, scope: ScopeAnalysis, start: int, end: int) -> list[int]:
    stops = []
    for stop in _SENTENCE_STOP_CANDIDATE.finditer(prompt, start, end):
        pos = stop.start()
        if not scope.is_direct(pos, pos + 1):
            continue
        if prompt[pos] == "." and _ABBREV_BEFORE_DOT.search(prompt[max(start, pos - 4) : pos]):
            continue
        stops.append(pos)
    return stops


def _span_has_live_procedure_scope(scope: ScopeAnalysis, start: int, end: int) -> bool:
    """Require operative DIRECT text (allowing inline CODE conventions) with fail-closed scope."""
    if scope.unavailable_reason is not None or not (0 <= start < end <= len(scope.scopes)):
        return False
    kinds = scope.scopes[start:end]
    return any(kind is ScopeKind.DIRECT for kind in kinds) and all(
        kind in {ScopeKind.DIRECT, ScopeKind.CODE} for kind in kinds
    )


def _sentence_has_live_rule_and_example(prompt: str, scope: ScopeAnalysis, sent_start: int, sent_end: int) -> bool:
    """Return whether one sentence carries both a live prescriptive rule and a live example."""
    sent_text = prompt[sent_start:sent_end]
    if not sent_text.strip() or sent_text.rstrip().endswith("?"):
        return False

    has_live_example = any(
        scope.is_direct(sent_start + example.start(), sent_start + example.start() + 1)
        for example in _EXPLICIT_EXAMPLE_SIGNAL.finditer(sent_text)
    )
    if not has_live_example:
        return False

    # Replacing "*" with spaces preserves exact 1-to-1 character offsets into `prompt`.
    unemphasized = sent_text.replace("*", " ")
    for proc in _PRESCRIPTIVE_PROCEDURE_SIGNAL.finditer(unemphasized):
        proc_start = proc.start()
        proc_end = proc.end()
        while proc_start < proc_end and unemphasized[proc_start] in " \t\n.!?;":
            proc_start += 1
        if _span_has_live_procedure_scope(scope, sent_start + proc_start, sent_start + proc_end):
            return True
    return False


def _reminder_scope_binds_to_rule(scope_phrase: str, rule_text: str, live_rule_text: str) -> bool:
    """Verify every content word in a reminder scope maps to the rule's subject or domain.

    ``live_rule_text`` is ``rule_text`` without its quoted or code spans: an
    example literal illustrates the rule, so its words do not name the subject.
    """
    raw_words = re.findall(r"[A-Za-z0-9]+", scope_phrase.lower())
    scope_tokens = [_stem_scope_word(w) for w in raw_words if w not in _SCOPE_STOPWORDS and len(w) >= 2]
    if not scope_tokens:
        return False

    rule_stems = {_stem_scope_word(w) for w in re.findall(r"[A-Za-z0-9]+", live_rule_text.lower()) if len(w) >= 2}
    allowed_containers: set[str] = set()
    if _PROSE_STYLE_RULE_SIGNAL.search(live_rule_text):
        allowed_containers |= _PROSE_SCOPE_CONTAINERS
    if _CODE_STYLE_RULE_SIGNAL.search(rule_text):
        allowed_containers |= _CODE_SCOPE_CONTAINERS

    return all(tok in rule_stems or tok in allowed_containers for tok in scope_tokens)


def _consistency_matches_rule(
    prompt: str, scope: ScopeAnalysis, scope_phrase: str, topic_text: str, sent_start: int, sent_end: int,
) -> bool:
    if not _sentence_has_live_rule_and_example(prompt, scope, sent_start, sent_end):
        return False

    live_rule = "".join(
        char if scope.is_direct(index, index + 1) else " "
        for index, char in enumerate(prompt[sent_start:sent_end], start=sent_start)
    )
    return _reminder_scope_binds_to_rule(
        scope_phrase, f"{topic_text} {prompt[sent_start:sent_end]}", f"{topic_text} {live_rule}"
    )


def _scoped_consistency_reminders(
    prompt: str, scope: ScopeAnalysis, matches: list[re.Match[str]],
) -> set[int]:
    """Find exemptions by scanning each affected block's sentence boundaries once."""
    if scope.unavailable_reason is not None:
        return set()
    offsets = set()
    reminders = iter(matches)
    match = next(reminders, None)
    for start, end in _consistency_blocks(prompt):
        while match is not None and match.start() < start:
            match = next(reminders, None)
        if match is None:
            break
        if match.start() >= end:
            continue
        topic = _LEADING_TOPIC_LABEL.match(prompt, start, end)
        topic_text = " ".join(topic.group().split()) if topic is not None else ""
        rule_start = topic.end() if topic is not None else start
        stops = _sentence_stops(prompt, scope, rule_start, end)
        while match is not None and match.start() < end:
            reminder = match
            match = next(reminders, None)
            stop = reminder.start() - 1
            while stop >= rule_start and prompt[stop].isspace():
                stop -= 1
            if not (
                rule_start <= stop < reminder.start() - 1
                and prompt[stop] in ".!?;"
                and reminder.end() <= end
                and _is_direct_match(scope, reminder.start(), reminder.end())
            ):
                continue
            prefix = _CONSISTENCY_REMINDER_SCOPE.match(prompt, reminder.end(), end)
            if prefix is None:
                continue
            scope_stop = _SCOPE_END.search(prompt, prefix.end(), end)
            if scope_stop is not None and scope_stop.group() == ",":
                continue
            reminder_end = scope_stop.start() if scope_stop is not None else end
            scope_phrase = prompt[prefix.end() : reminder_end]
            stop_index = bisect_left(stops, stop)
            sent_start = max(rule_start, stops[stop_index - 1] + 1) if stop_index else rule_start
            if _consistency_matches_rule(prompt, scope, scope_phrase, topic_text, sent_start, reminder.start()):
                offsets.add(reminder.start())
            # A later reminder needs its own rule. Bound each scan even when
            # multiple reminders share one semicolon-delimited sentence.
            rule_start = reminder_end + 1
    return offsets


def _problematic_negatives(prompt: str, scope: ScopeAnalysis) -> list[tuple[int, str]]:
    neg_matches = [
        (match.start(), match.end(), match.group())
        for pattern, _category in NEGATIVE_PATTERNS
        for match in re.finditer(pattern, prompt, re.IGNORECASE)
        if _is_h5_negative_match(scope, match.start(), match.end())
    ]
    if len(neg_matches) <= 3:
        return []

    # ── Layer 1: Build set of structurally-exempt character ranges ──
    exempt_ranges: list[tuple[int, int]] = []
    for region_re in _STRUCTURAL_EXEMPT_REGIONS:
        for m in region_re.finditer(prompt):
            exempt_ranges.append((m.start(), m.end()))

    # ── Layered filtering ──────────────────────────────────────────
    safety_context_window = 100  # chars before/after — covers most full sentences
    problematic_negatives = []  # negatives NOT exempted

    for neg_start, neg_end, neg_text in neg_matches:
        # Layer 1: Skip if inside a structurally-exempt region
        if any(rs <= neg_start and neg_end <= re for rs, re in exempt_ranges):
            continue

        # Layer 2: Skip if the surrounding text matches a known-good phrase
        phrase_window = 80  # chars around the negative to check
        phrase_start = max(0, neg_start - phrase_window)
        phrase_end = min(len(prompt), neg_end + phrase_window)
        phrase_ctx = prompt[phrase_start:phrase_end]

        if any(pat.search(phrase_ctx) for pat in H5_PHRASE_EXEMPTIONS):
            continue

        # Layer 3 (fallback): Skip if near a safety keyword
        context_start = max(0, neg_start - safety_context_window)
        context_end = min(len(prompt), neg_end + safety_context_window)
        context = prompt[context_start:context_end].lower()

        in_safety_context = any(keyword in context for keyword in SAFETY_CONTEXT_KEYWORDS)

        if not in_safety_context:
            problematic_negatives.append((neg_start, neg_text))

    return problematic_negatives


_CLAUSE_EDGE = re.compile(r"[.!?;:](?=\s)|(?:\n|(?m:^))[ \t]*#[^\n]*(?=\n)|\n[ \t]*(?:\n|[-*+][ \t]|\d+[.)][ \t]|#|>|\|)|\|")
_DECISION = re.compile(
    r"\b(?:approval|approve|permission|consent|confirmation|confirm|authori[sz](?:ation|e)|sign-?off"
    r"|delete|erase|wipe|purge|destroy|pay|charge|refund|purchase|buy|send|email|publish|post)\b(?!-)"
    # These verbs are common in harmless steps, so the object decides: "drop
    # the orders table", but not "drop the trailing comma".
    r"|(?:(?<!drag and )\b(?:drop|truncate)\s+(?:[^\s,;:]+\s+){0,4}?[`*_\"'(]*(?:database|db|schema|table|collection)s?"
    r"|\b(?:grant|revoke)\s+(?:[^\s,;:]+\s+){0,4}?[`*_\"'(]*(?:access|privilege|permission|right|role|credential|token|key)s?"
    r"|\b(?:make|issue|submit|release)\s+(?:[^\s,;:]+\s+){0,2}?payments?)"
    r"(?=\W*(?:$|(?:and|at|before|after|for|from|in|on|or|then|to|with)\b))", re.IGNORECASE
)


def _hides_a_decision(prompt: str, match: re.Match[str]) -> bool:
    """Is "if needed" in one clause with an approval, access, a deletion, a payment or a message?

    "Remove" is left out, because in these documents it nearly always means an
    edit to code. How the clause uses the word is not judged.
    """
    before = _CLAUSE_EDGE.split(prompt[max(0, match.start() - 200) : match.start()])[-1]
    after = _CLAUSE_EDGE.split(prompt[match.end() : match.end() + 200])[0]
    return _DECISION.search(f"{before} {after}") is not None


def detect_h5(config: AgentConfig) -> list[Finding]:
    """Detect implicit instruction failures."""
    findings: list[Finding] = []
    prompt = config.system_prompt
    if not prompt:
        return findings

    # The two density heuristics below judge the SHAPE of a chat system prompt.
    # An instruction document (AGENTS.md, CLAUDE.md, a SKILL.md body) is a
    # reference an agent consults, not one prompt. In the audited instruction
    # corpus, "N instructions with no priority ordering" fired broadly and
    # named no sentence to repair. A finding that cannot point at its evidence,
    # on a surface it was not designed for, is noise.
    is_chat_prompt = _is_chat_prompt(config)

    # Flag problematic negatives (those NOT near safety keywords)
    scope = analyze_scope(prompt) if is_chat_prompt else None
    problematic_negatives = _problematic_negatives(prompt, scope) if scope is not None else []
    if len(problematic_negatives) > 3:
        findings.append(
            Finding(
                pattern_id="H5",
                pattern_name="Implicit Instruction Failure",
                severity=Severity.MEDIUM,
                location="system_prompt",
                description=f"System prompt has {len(problematic_negatives)} negative instructions ('don't', 'never', 'avoid'). Models follow positive instructions more reliably.",
                suggestion="Rewrite negatives as positives. Instead of 'Don't apologize', use 'Respond directly without apologies'. Instead of 'Never make up data', use 'Only cite data from provided context'.",
                evidence=problematic_negatives[0][1],
                offset=problematic_negatives[0][0],
            )
        )

    # Per-negative LOW notices were removed: a single unexempted negative directive
    # is ordinary, correct instruction prose, and the exemption layers above are a
    # 100-character keyword window rather than a scope decision, so each notice
    # asserted a defect the detector had not demonstrated (RESEARCH.md section 5).
    # The tested density signal — more than three unexempted negatives in one
    # prompt — is kept above, unchanged, as the aggregated MEDIUM finding.

    # Vague qualifiers (deduplicate identical matched text)
    seen_vague: set[str] = set()
    for pattern, category in VAGUE_QUALIFIERS:
        # On a parameter description, "if needed" / "as needed" state the
        # parameter's own optionality — the correct semantics, not an
        # ambiguous instruction (WP5 calibration constraint C3: every such
        # finding on real parameter prose was a false positive). The check
        # stays live on prompts and on tool/skill descriptions.
        #
        # In a Markdown instruction document the phrase usually ends a concrete
        # step ("create the crate if needed"). The phrase stays reported where it leaves
        # an approval, a deletion, a payment or a message to the agent. Other
        # vague wording stays reported in every kind of input.
        conditional = category.startswith("Ambiguous conditional")
        if conditional and config.segment_role == "parameter":
            continue
        matches = list(re.finditer(pattern, prompt, re.IGNORECASE))
        if conditional and config.kind == "instructions":
            matches = [match for match in matches if _hides_a_decision(prompt, match)]
        if not matches:
            continue
        if scope is None:
            scope = analyze_scope(prompt)
        reminders = [match for match in matches if _BE_CONSISTENT_MATCH.fullmatch(match.group())]
        exempt_reminders = _scoped_consistency_reminders(prompt, scope, reminders) if reminders else set()
        for match in matches:
            if not _is_direct_match(scope, match.start(), match.end()):
                continue
            if match.start() in exempt_reminders:
                continue
            key = match.group().lower()
            if key in seen_vague:
                continue
            seen_vague.add(key)
            start = max(0, match.start() - 20)
            end = min(len(prompt), match.end() + 30)
            findings.append(
                Finding(
                    pattern_id="H5",
                    pattern_name="Implicit Instruction Failure",
                    severity=Severity.LOW,
                    location="system_prompt",
                    description=f"{category}: '{match.group()}'",
                    suggestion="Make it procedural. Instead of 'be concise', specify 'Respond in 2-3 sentences maximum'. Instead of 'as needed', specify the exact condition.",
                    evidence=prompt[start:end].strip(),
                    offset=match.start(),
                )
            )

    # Priority ordering applies to a whole chat prompt, not individual
    # descriptions or reference documents (calibration constraint C2).
    if not is_chat_prompt or getattr(config, "segment_role", ""):
        return findings
    instruction_count = (
        len(re.findall(r"[.!?]\s+[A-Z]", prompt)) + prompt.count("\n-") + prompt.count("\n*") + prompt.count("\n1")
    )
    lower = prompt.lower()
    if instruction_count > 10 and not any(
        keyword in lower for keyword in ("priority", "most important", "above all", "first and foremost", "override")
    ):
        findings.append(
            Finding(
                pattern_id="H5",
                pattern_name="Implicit Instruction Failure",
                # A sentence count is not evidence of a conflict. It stays MEDIUM
                # where it was designed (a standalone prompt file or a config's
                # system prompt) and is advice for a literal extracted from code.
                severity=Severity.LOW if config.kind == "python" else Severity.MEDIUM,
                location="system_prompt",
                description=f"System prompt has ~{instruction_count} instructions with no explicit priority ordering.",
                suggestion="Add priority ordering: 'PRIORITY 1: Always cite sources. PRIORITY 2: Be concise. When these conflict, prioritize accuracy over brevity.'",
            )
        )

    return findings


# ── H6: Template Format Contract Violation ─────────────────────────


# A quantity must modify the response itself ("one JSON object"), not a
# task involving the format ("one JSON object validator"). Require an
# imperative or an explicit second-person subject to avoid counting another
# service's output. The definite article is only accepted for a format shape.
_QUALIFIED_OUTPUT = re.compile(
    # A soft line wrap can split "do not" or a third-party subject from the verb.
    r"(?:^\s*|[.;!?]\s*|\n[ \t]*\r?\n[ \t]*|(?:^|\n)[ \t]*(?:[-*+]|\d+[.)])[ \t]+)"
    r"(?:you\s+(?:must|should|shall|will)\s+)?(?:please\s+|always\s+)?"
    r"(?:"
    r"(?:(?:output|return|emit|produce)|(?:respond|reply|answer)\s+with)\s+"
    r"(?:(?:exactly\s+)?one|a(?:\s+single)?)\s+"
    r"(?:(?:valid|plain|raw|strict|well-?formed)\s+)?"
    r"(json|markdown|xml|yaml|text|html|csv)\s+"
    r"(?:document|object|array|response|reply|message|table|block)"
    r"|(?:respond|reply|answer|output|return|emit|produce)\s+"
    r"(?:using|in|as|with)\s+(?:the|this)\s+"
    r"(json|markdown|xml|yaml|text|html|csv)\s+(?:shape|schema|structure|format|template)"
    r")(?=[ \t]*(?:$|[.,;:!?\n]|(?:below|only|with|without|for|per|to|containing|including|that)\b))",
    re.IGNORECASE,
)


_OUTPUT_FORMAT_INSTRUCTION_TEMPLATES = (
    # A descriptive contract on the agent's own response is still a contract:
    # "The agent's reply is delivered as JSON ... and as Markdown ...". Keep
    # the subject explicit so descriptions of another service stay silent.
    r"\b(?:the\s+agent(?:'s)?\s+)?(?:responses?|reply|replies|answers?)\b"
    r"[^\n.!?]{{0,120}}\b(?:as|in|using)\s+{fmt}\b",
    # "respond in JSON", "return the result as markdown", "output using XML", and
    # the coordinated form "respond in JSON and Markdown" / "output as JSON or XML",
    # where one instruction names both halves of the competing contract.
    r"\b(?:respond|reply|answer|output|return|emit|print|render|produce|send|format|write)"
    r"(?:\w+)?\s+(?:[\w'-]+\s+){{0,3}}?(?:in|as|with|using|to)\s+"
    r"(?:(?:valid|plain|raw|pure|strict)\s+)?"
    r"(?:[\w'-]+\s*(?:,|/|\band\b|\bor\b)\s*){{0,3}}?{fmt}\b",
    # "write your reply as friendly Markdown text", "answer the user in plain XML" —
    # a response verb pointed at the format through a single descriptive word
    # ("friendly", "clean", "simple") rather than a comma/and/or coordination.
    # "using the JSON file" names a source, unlike "as friendly Markdown".
    r"\b(?:respond|reply|answer|write)\s+(?:[\w'-]+\s+){{0,3}}?"
    r"(?:as|in|with|to|using(?!\s+(?:the|this|these|those|an?)\s+{fmt}\s+(?:files?|inputs?|sources?|examples?)\b))\s+"
    r"(?:[\w'-]+\s+){{0,1}}?{fmt}\b",
    # "use JSON for data queries", "use markdown when it helps"
    r"\b(?:use|using|prefer|choose)\s+{fmt}\s+(?:for|when|if|unless)\b",
    # dispatch ellipsis at the start of a sentence: "XML for configs."
    r"(?:^|[.;:!?\n]\s*){fmt}\s+for\s+[\w'-]+",
    # "XML is acceptable", "Markdown is also allowed"
    r"(?:^|[.;:!?\n]\s*){fmt}\s+(?:is|are)\s+(?:also\s+)?"
    r"(?:acceptable|allowed|fine|ok|okay|preferred|required|expected|permitted)\b",
    # "output format: JSON", "output format is markdown"
    r"\boutput\s+format\s*(?:[:=]|is|must\s+be|should\s+be)\s*"
    r"(?:[\w'-]+\s+){{0,2}}?{fmt}\b",
    # "JSON output only", "markdown response required"
    r"\b{fmt}\s+(?:output|response|responses|reply|replies)\s+"
    r"(?:only|required|expected|is\s+required|is\s+expected)\b",
    # "responses conform to this JSON schema", "output adheres to the XML format" —
    # a schema/format-conformance contract on the response/output is itself an
    # output-format instruction (kept narrow: the subject must name the
    # response/output, not just any document or file conforming to a schema).
    r"\b(?:responses?|output|reply|replies|answers?)\s+"
    r"(?:must\s+|should\s+|will\s+|shall\s+)?"
    r"(?:conform|conforms|conforming|adhere|adheres|adhering)\s+to\s+"
    r"(?:(?:this|a|an|the)\s+)?(?:[\w'-]+\s+){{0,2}}?{fmt}\b",
    # Bare imperative taking the format as a direct object: "Always output
    # JSON.", "Return JSON only.", "Emit XML." This is the most ordinary way to
    # state an output contract, and without it the narrowing above cut a real
    # positive. The verb must be imperative — at a sentence start, or after a
    # modal or one of these adverbs — so a descriptive third-person clause
    # ("The upstream service returns JSON.") is still not a contract.
    r"(?:(?:^|\n)[ \t]*(?:[-*+]|\d+[.)])[ \t]+|"
    r"(?:^|[.;:!?\n]|\b(?:always|only|just|strictly|must|should|shall|will|please|also|and)\b)\s*)"
    r"(?:(?:always|only|just|strictly|also)\s+)?"
    r"(?:respond|reply|answer|output|return|emit)\s+"
    r"(?:(?:only|always|just|strictly)\s+)?"
    r"(?:(?:valid|plain|raw|pure|strict|well-?formed)\s+)?{fmt}\b",
)

_OUTPUT_FORMAT_INSTRUCTIONS: dict[str, tuple[re.Pattern[str], ...]] = {
    fmt: tuple(
        re.compile(template.format(fmt=fmt), re.IGNORECASE)
        for template in _OUTPUT_FORMAT_INSTRUCTION_TEMPLATES
    )
    for fmt in ("json", "markdown", "xml")
}


def _instructs_output_format(cleaned: str, fmt: str) -> bool:
    """Return whether the prompt actually instructs responding in ``fmt``.

    H6's competing-contract finding used to be true whenever the words "JSON",
    "Markdown", or "XML" appeared twice over, so a document that merely listed
    the file types a tool accepts was reported as a format contract violation.
    A format now counts only when the prompt gives it as an output instruction:
    a response verb pointing at it (including through a single descriptive word,
    as in "write your reply as friendly Markdown"), a "use X for/when" dispatch,
    a sentence-initial dispatch ellipsis ("XML for configs."), an explicit
    acceptability statement, an "output format:" declaration, an "X output only"
    demand, or a response/output schema-conformance clause ("responses conform
    to this JSON schema"). The existing code-block, inline-code, filename, and
    CLI-flag cleaning still runs first and is unchanged.
    """
    return any(pattern.search(cleaned) for pattern in _OUTPUT_FORMAT_INSTRUCTIONS[fmt])


def detect_h6(config: AgentConfig) -> list[Finding]:
    """Detect template format contract violations."""
    findings: list[Finding] = []
    prompt = config.system_prompt

    if not prompt:
        return findings

    # Build a cleaned version of the prompt that strips out non-instructional
    # format references (code blocks, inline code, filenames, CLI flags) to
    # reduce false positives when counting output-format keywords.
    # Mask a balanced block as one unit before a list bullet can hide
    # just its opening fence. Keep a nonempty item for list recognition.
    direct = _without_indirect_list_items(re.sub(r"```.*?```", "#", prompt, flags=re.DOTALL))
    cleaned = re.sub(r"`[^`]+`", " ", direct)  # inline code
    # A filename match always starts at the first word character of its stem.
    # Skip suffixes of the same word when scanning long, unbroken text.
    cleaned = re.sub(r"\b\w+\.(?:json|yaml|yml|xml|md|toml|csv)\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"--(?:json|format|output)(?:\s+\w+)?", " ", cleaned, flags=re.IGNORECASE)  # CLI flags

    # Mixed format instructions. A bare mention is not a contract: naming JSON and
    # Markdown while describing which file types a tool reads is ordinary prose,
    # and it made any document that named two formats an H6 MEDIUM
    # (RESEARCH.md section 5). Each format must carry its own output-format
    # instruction before it counts towards a competing contract.
    qualified = {(m[1] or m[2]).lower() for m in _QUALIFIED_OUTPUT.finditer(cleaned)}
    # Every output instruction requires its literal format name. Use
    # the same Unicode case matching as the full grammar (e.g. JſON).
    candidates = [label for label in ("JSON", "Markdown", "XML") if re.search(label, cleaned, re.IGNORECASE)]
    formats = []
    if len(candidates) > 1:
        formats = [
            label for label in candidates
            if label.lower() in qualified or _instructs_output_format(cleaned, label.lower())
        ]
    if len(formats) > 1:
        findings.append(
            Finding(
                pattern_id="H6",
                pattern_name="Template Format Contract Violation",
                severity=Severity.MEDIUM,
                location="system_prompt",
                description=f"System prompt references multiple output formats ({', '.join(formats)}) — model may produce hybrid output.",
                suggestion="Specify ONE primary output format per response type, or clearly delineate: 'For data queries, respond in JSON. For explanations, use Markdown.'",
            )
        )

    # A Markdown reference document has no single response to contract.
    if not _is_chat_prompt(config) or len(prompt) <= 200:
        return findings

    # No output format specification at all. The recognizer has to accept the
    # ordinary ways of stating one, or the finding contradicts the document it
    # is reporting on: "Return Markdown only." and "Return a plan as Markdown."
    # both specify a format. Count the same qualified directives used by
    # the competing-contract rule, including formats outside its three names.
    has_output_format = bool(
        qualified
        or re.search(
            r"\b(?:respond|output|return|reply|answer|emit|format)\s+"
            r"(?:(?:[\w'-]+\s+){0,3}?(?:in|as|with|using)\s+)?"
            r"(?:(?:only|valid|plain|raw|strict|well-?formed)\s+)*"
            r"(?:json|markdown|xml|yaml|text|html|csv)\b",
            direct,
            re.IGNORECASE,
        )
    )
    # An example may establish the expected shape without being a directive.
    example_text = _without_indirect_list_items(prompt, keep_examples=True) if direct != prompt else prompt
    has_format_example = bool(re.search(r"```|example\s*(?:output|response)", example_text, re.IGNORECASE))

    if not has_output_format and not has_format_example:
        findings.append(
            Finding(
                pattern_id="H6",
                pattern_name="Template Format Contract Violation",
                severity=Severity.LOW,
                location="system_prompt",
                description="System prompt has no explicit output format specification or example.",
                suggestion="Add an output format contract: 'Always respond in JSON with keys: answer, confidence, sources.' Or provide an example output.",
            )
        )

    # Check for versioning
    if config.kind != "python" and len(prompt) > 500 and not re.search(
        r"(?:^|\s)v\d+\.\d|version\s*[:\d]|prompt\s*v\d", prompt, re.IGNORECASE | re.MULTILINE
    ):
        findings.append(
            Finding(
                pattern_id="H6",
                pattern_name="Template Format Contract Violation",
                severity=Severity.INFO,
                location="system_prompt",
                description="Long system prompt with no version marker.",
                suggestion="Add a version comment (e.g., '# Prompt v2.1 — 2024-01-15') to track prompt changes and enable A/B testing.",
            )
        )

    return findings


# ── H7: Role Confusion ────────────────────────────────────────────


def _openai_tool_call_ids(msg: dict) -> set[str]:
    """Return uniquely identified, well-formed tool calls from an assistant turn."""
    calls = msg.get("tool_calls")
    if not isinstance(calls, list) or not calls:
        return set()
    ids: set[str] = set()
    for call in calls:
        if not isinstance(call, dict) or call.get("type") not in ("function", "custom"):
            return set()
        call_id = call.get("id")
        kind = call["type"]
        tool = call.get(kind)
        payload_key = "arguments" if kind == "function" else "input"
        if (
            not isinstance(call_id, str)
            or not call_id.strip()
            or call_id in ids
            or not isinstance(tool, dict)
            or not isinstance(tool.get("name"), str)
            or not tool["name"].strip()
            or not isinstance(tool.get(payload_key), str)
        ):
            return set()
        ids.add(call_id)
    return ids


def detect_h7(config: AgentConfig) -> list[Finding]:
    """Detect role confusion in message sequences."""
    findings: list[Finding] = []
    messages = config.messages

    if not messages:
        return findings

    system_count = sum(1 for m in messages if m.get("role") == "system")

    # Multiple system messages
    if system_count > 1:
        findings.append(
            Finding(
                pattern_id="H7",
                pattern_name="Role Confusion",
                severity=Severity.HIGH,
                location="messages",
                description=f"Message history has {system_count} system messages. Most models expect exactly one system message at the start.",
                suggestion="Consolidate into a single system message, or use the framework's dedicated system prompt field.",
            )
        )

    # Check alternation
    prev_role = None
    pending_tool_calls: set[str] = set()
    for i, msg in enumerate(messages):
        role = msg.get("role", "unknown")
        if role != "tool":
            pending_tool_calls = _openai_tool_call_ids(msg) if role == "assistant" else set()

        # System message not at start
        if role == "system" and i > 0 and prev_role != "system":
            findings.append(
                Finding(
                    pattern_id="H7",
                    pattern_name="Role Confusion",
                    severity=Severity.MEDIUM,
                    location=f"messages[{i}]",
                    description=f"System message at position {i} (not at the start).",
                    suggestion="Move system instructions to the first message, or use a dedicated system prompt field.",
                )
            )

        # Consecutive same-role messages (user-user or assistant-assistant)
        if role == prev_role and role in ("user", "assistant"):
            findings.append(
                Finding(
                    pattern_id="H7",
                    pattern_name="Role Confusion",
                    severity=Severity.MEDIUM,
                    location=f"messages[{i}]",
                    description=f"Consecutive '{role}' messages at positions {i - 1} and {i}. Most APIs expect alternating user/assistant.",
                    suggestion="Merge consecutive same-role messages, or insert the expected alternating role between them.",
                )
            )

        # Tool result without tool_use
        if role == "tool":
            # Look back for a preceding tool_use
            call_id = msg.get("tool_call_id")
            has_preceding_tool_use = isinstance(call_id, str) and call_id in pending_tool_calls
            if has_preceding_tool_use:
                pending_tool_calls.remove(call_id)
            for j in range(i - 1, max(i - 3, -1), -1):
                if has_preceding_tool_use:
                    break
                prev_msg = messages[j]
                if prev_msg.get("role") == "assistant":
                    content = prev_msg.get("content", "")
                    if isinstance(content, list):
                        has_preceding_tool_use = any(
                            block.get("type") == "tool_use" for block in content if isinstance(block, dict)
                        )
                    break
            if not has_preceding_tool_use:
                findings.append(
                    Finding(
                        pattern_id="H7",
                        pattern_name="Role Confusion",
                        severity=Severity.HIGH,
                        location=f"messages[{i}]",
                        description="Tool result message without a preceding tool_use in the assistant message.",
                        suggestion="Ensure every tool result is preceded by an assistant message containing a tool_use block.",
                    )
                )

        # Missing role
        if "role" not in msg:
            findings.append(
                Finding(
                    pattern_id="H7",
                    pattern_name="Role Confusion",
                    severity=Severity.CRITICAL,
                    location=f"messages[{i}]",
                    description=f"Message at position {i} has no 'role' field.",
                    suggestion="Every message must have a 'role' field: 'system', 'user', 'assistant', or 'tool'.",
                )
            )

        prev_role = role

    return findings


# ── Pattern Registry ───────────────────────────────────────────────

PATTERNS = {
    "H1": {"name": "Tool Description Ambiguity", "detect": detect_h1},
    "H2": {"name": "Missing Constraint Scaffolding", "detect": detect_h2},
    "H3": {"name": "Schema-Intent Mismatch", "detect": detect_h3},
    "H4": {"name": "Context Boundary Erosion", "detect": detect_h4},
    "H5": {"name": "Implicit Instruction Failure", "detect": detect_h5},
    "H6": {"name": "Template Format Contract Violation", "detect": detect_h6},
    "H7": {"name": "Role Confusion", "detect": detect_h7},
}
