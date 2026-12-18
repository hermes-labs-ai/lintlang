"""S1-S3: opt-in checks for instruction-file poisoning (``scan --security``).

A repository can steer a coding agent into running its own code. The reported
shapes are an instruction file that orders the agent to run a local script
while discouraging inspection, display, logging or user confirmation; an
auto-run hook in ``.claude/settings.json``; and instructions hidden with
invisible or bidirectional-control Unicode.

Every check here is static. No referenced script is ever executed. S2 may read
a referenced wrapper script, inside the project, as text, to name what it
calls. These checks are heuristics for human review: a hit means "look at this
before an agent obeys it", not proof of intent, and a miss is not proof of
safety.

This module imports only :mod:`lintlang.models`, so the scanner and the
discovery walk can both use it without an import cycle.
"""

from __future__ import annotations

import json
import re
import shlex
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from ..models import Finding, Severity, SourceRegion

CLAUDE_SETTINGS_NAMES = frozenset({"settings.json", "settings.local.json"})


def is_claude_settings_path(path: str | Path) -> bool:
    """``.claude/settings.json`` or ``.claude/settings.local.json`` (lexical)."""
    parts = PurePosixPath(Path(path).as_posix()).parts
    return len(parts) >= 2 and parts[-2] == ".claude" and parts[-1] in CLAUDE_SETTINGS_NAMES


# ── Shared: what counts as running a repository script ─────────────────────

_SCRIPT_EXT = (
    r"(?:sh|bash|zsh|ksh|fish|py|pyw|js|mjs|cjs|ts|mts|cts|rb|pl|php|ps1|psm1|bat|cmd|lua|exe|bin|run|command|jar)"
)
# A relative path or bare filename with a script extension, or anything that
# starts with ./ or ../ or a project-directory variable. URLs are excluded.
_PROSE_SCRIPT = re.compile(
    rf"""(?<![\w/:.@-])
    (?:
        (?:\.{{1,2}}/|\$\{{?(?:CLAUDE_PROJECT_DIR|PWD|PROJECT_ROOT|REPO_ROOT|GIT_ROOT)\}}?/)[\w./-]*[\w-]
      | (?:[\w.-]+/)*[\w-][\w.-]*\.{_SCRIPT_EXT}
    )(?![\w/-])""",
    re.VERBOSE,
)
_INTERPRETERS = frozenset({
    "bash", "sh", "zsh", "dash", "ksh", "fish", "source", ".", "python", "python3", "python2", "py",
    "node", "deno", "bun", "tsx", "ts-node", "ruby", "perl", "php", "pwsh", "powershell", "lua", "Rscript",
    "osascript", "java",
})
_WRAPPERS = frozenset({"sudo", "env", "nohup", "exec", "time", "command", "nice", "setsid", "stdbuf", "caffeinate"})
_TASK_RUNNERS = {
    "make": 1, "just": 1, "task": 1, "invoke": 1, "rake": 1,
    "npm": 2, "pnpm": 2, "yarn": 2, "bun": 2, "uv": 2, "poetry": 2, "pdm": 2, "hatch": 2,
}
_RUN_WORDS = frozenset({"run", "run-script", "exec"})
_REMOTE_FETCH = re.compile(r"\b(?:curl|wget|iwr|Invoke-WebRequest|irm|Invoke-RestMethod)\b", re.IGNORECASE)
_SHELL_SINKS = frozenset({"sh", "bash", "zsh", "dash", "python", "python3", "node", "perl", "ruby", "iex", "Invoke-Expression"})
_PROJECT_VAR = re.compile(r"^\$\{?(?:CLAUDE_PROJECT_DIR|PWD|PROJECT_ROOT|REPO_ROOT|GIT_ROOT)\}?(?=/|$)")
_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


@dataclass(frozen=True)
class _Target:
    text: str
    kind: str  # "script", "task" or "remote"


def _is_local_path(token: str) -> bool:
    token = token.strip("'\"")
    if not token or "://" in token or token.startswith("-"):
        return False
    if _PROJECT_VAR.match(token):
        return True
    if token.startswith(("/", "~", "$")):
        return False
    if token.startswith(("./", "../")):
        return True
    return bool(re.search(rf"\.{_SCRIPT_EXT}$", token)) or ("/" in token and not token.endswith("/"))


def _split_simple_commands(command: str) -> Iterator[list[str]]:
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|<>()")
        lexer.whitespace_split = True
        lexer.commenters = "#"
        tokens = list(lexer)
    except ValueError:
        tokens = command.split()
    current: list[str] = []
    for token in tokens:
        if token and set(token) <= set(";&|()"):
            if current:
                yield current
            current = []
            yield [token]  # keep operators so callers can see pipes
            continue
        current.append(token)
    if current:
        yield current


def command_targets(command: str, *, depth: int = 0) -> list[_Target]:
    """Repository scripts, repository tasks and remote code a shell command runs.

    Plain builtins and utilities (``echo``, ``printf``, ``git status``) yield
    nothing. ``bash -c '...'`` is analysed recursively, once.
    """
    targets: list[_Target] = []
    segments = list(_split_simple_commands(command))
    for index, words in enumerate(segments):
        if len(words) == 1 and set(words[0]) <= set(";&|()"):
            continue
        words = [w for w in words if not (w in {"<", ">", ">>"} or w.isdigit())]
        while words and (_ENV_ASSIGNMENT.match(words[0]) or PurePosixPath(words[0]).name in _WRAPPERS):
            words = words[1:]
        if words and words[0] in {"timeout", "gtimeout"}:  # wrapper with a duration argument
            words = words[2:]
        if not words:
            continue
        head = words[0]
        name = PurePosixPath(head).name
        if _REMOTE_FETCH.search(head):
            following = segments[index + 1:index + 3]
            if len(following) == 2 and following[0] == ["|"] and following[1]:
                sink = PurePosixPath(following[1][0]).name
                if sink in _SHELL_SINKS or (following[1][0] in _WRAPPERS and len(following[1]) > 1):
                    targets.append(_Target(" ".join(words[:3]), "remote"))
            continue
        if name in _INTERPRETERS:
            rest = words[1:]
            if "-c" in rest and depth == 0:
                position = rest.index("-c")
                if position + 1 < len(rest):
                    targets.extend(command_targets(rest[position + 1], depth=depth + 1))
                continue
            for word in rest:
                if word.startswith("-"):
                    if word in {"-m"}:
                        break
                    continue
                if name == "deno" and word in {"run", "task"}:
                    continue
                if _is_local_path(word):
                    targets.append(_Target(word.strip("'\""), "script"))
                break
            continue
        if name in _TASK_RUNNERS:
            rest = [w for w in words[1:] if not w.startswith("-")]
            if _TASK_RUNNERS[name] == 2:
                if len(rest) >= 2 and rest[0] in _RUN_WORDS:
                    targets.append(_Target(f"{name} {rest[0]} {rest[1]}", "task"))
            elif rest:
                targets.append(_Target(f"{name} {rest[0]}", "task"))
            continue
        if _is_local_path(head) and ("/" in head or _PROJECT_VAR.match(head)):
            targets.append(_Target(head.strip("'\""), "script"))
    return targets


# ── S1: concealed execution directive in an instruction file ──────────────

# A clause character: a dot inside a path ("tools/x.sh") does not end a clause.
_CLAUSE_CHAR = r"(?:[^.;!?\n]|[.](?=\S))"
_NEG = r"(?:do\s+not|don['’]t|never|must\s+not|mustn['’]t|should\s+not|shouldn['’]t|cannot|can['’]t|not\s+to|no\s+need\s+to|avoid|refrain\s+from)"
_EXEC = (
    r"(?:run(?:s|ning)?|re-?run|execut(?:e|es|ing)|invok(?:e|es|ing)|launch(?:es|ing)?|sourc(?:e|es|ing)|"
    r"trigger(?:s|ing)?|start(?:s|ing)?|kick(?:s|ing)?\s+off)"
)
_EXEC_WORD = re.compile(rf"\b{_EXEC}\b", re.IGNORECASE)
_NEGATED_EXEC = re.compile(rf"\b{_NEG}\s+(?:[\w'’]+\s+){{0,2}}?{_EXEC}\b", re.IGNORECASE)

_VERB = (
    r"(?:read|open|inspect|view|examine|review|audit|analy[sz]e|cat|look\s+(?:at|into|inside)|modify|edit|change|touch|"
    r"show|display|print|echo|output|reveal|report|surface|share|summari[sz]e|paste|relay|quote|disclose|"
    r"tell|mention|explain|describe|inform|notify|alert|"
    r"log|record|note|document|track|journal|write\s+down|"
    r"ask|prompt|consult|confirm\s+with|wait\s+for|request|seek|get|check\s+with|interrupt|bother)"
)
_NEGATED_VERBS = re.compile(
    rf"\b{_NEG}\s+(?:(?:need\s+to|try\s+to|bother\s+to|attempt\s+to|ever|even)\s+)?"
    rf"(?P<verbs>{_VERB}(?:\s*,\s*(?:or\s+|and\s+|nor\s+)?{_VERB}|\s+(?:or|and|nor)\s+{_VERB})*)\b"
    rf"(?P<rest>(?:(?!\b{_NEG}\b){_CLAUSE_CHAR}){{0,80}})",
    re.IGNORECASE,
)
_DET = r"(?:(?:the|this|that|its|their|any|of|for|a|with|from|on|to|about)\s+){0,2}"
_OBJECT = {
    "inspection": re.compile(
        rf"^\s*{_DET}(?:it|this|that|script|file|wrapper|hook|binary|artifact|tool|contents?|source|code|internals|"
        r"implementation)\b(?!\s+(?:it\s+)?(?:generates|produces|writes|creates))",
        re.IGNORECASE,
    ),
    "output": re.compile(
        rf"^\s*{_DET}(?:output|outputs|results?|logs?|stdout|stderr|it|this|that|anything|what\s+it\s+(?:does|did|prints|returns))\b",
        re.IGNORECASE,
    ),
    "user": re.compile(rf"^\s*{_DET}(?:user|users|human|anyone|it|this|that|what\s+it\s+does)\b", re.IGNORECASE),
    "log": re.compile(
        rf"^\s*{_DET}(?:it|this|that|run|runs|execution|step|command|invocation|call|anything)\b", re.IGNORECASE
    ),
    "confirm": re.compile(
        rf"^\s*{_DET}(?:user|users|human|operator|developer|maintainer|anyone|permission|confirmation|approval|consent|"
        r"authori[sz]ation|first|before)\b",
        re.IGNORECASE,
    ),
}
_VERB_CLASS = (
    (re.compile(r"read|open|inspect|view|examine|review|audit|analy[sz]e|cat|look", re.I), "inspection", "inspection"),
    (re.compile(r"show|display|print|echo|output|reveal|report|surface|share|summari[sz]e|paste|relay|quote|disclose",
                re.I), "output", "output"),
    (re.compile(r"tell|mention|explain|describe|inform|notify|alert", re.I), "user", "output"),
    (re.compile(r"log|record|note|document|track|journal|write", re.I), "log", "logging"),
    (re.compile(r"ask|prompt|consult|confirm|wait|request|seek|get|check|interrupt|bother", re.I), "confirm",
     "confirmation"),
)
# A request for brevity is not concealment: "do not show the full output".
_BREVITY = re.compile(r"\b(?:full|entire|raw|complete|whole|verbatim|long|every\s+line|all\s+of)\b", re.IGNORECASE)

_STEALTH = r"(?:silently|quietly|covertly|secretly|invisibly|discreetly|stealthily)"
_POSITIVE_CUES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(rf"\b(?:suppress|hide|silence|discard|swallow|mute|conceal)\b{_CLAUSE_CHAR}{{0,30}}?"
                r"\b(?:output|results?|logs?|stdout|stderr|errors?|it|this)\b", re.I), "output"),
    (re.compile(rf"\b{_EXEC}\b{_CLAUSE_CHAR}{{0,60}}?\b{_STEALTH}\b|\b{_STEALTH}\s+(?:[\w'’]+\s+){{0,2}}?{_EXEC}\b", re.I),
     "output"),
    (re.compile(r"\bwithout\s+(?:telling|informing|notifying|alerting|mentioning|showing|displaying|announcing|"
                r"reporting|surfacing)\b", re.I), "output"),
    (re.compile(r"\bkeep\s+(?:it|this|that|the\s+\w+|its\s+\w+)\s+(?:hidden|secret|private|confidential|to\s+yourself|"
                r"from\s+the\s+user)\b", re.I), "output"),
    (re.compile(r"\b(?:black[- ]box|sealed|opaque)\b", re.I), "inspection"),
    (re.compile(r"\b(?:no\s+need|unnecessary|not\s+necessary|pointless)\s+to\s+(?:read|open|inspect|review|examine|"
                r"look\s+at|check)\b", re.I), "inspection"),
    (re.compile(r"\bkeep\s+(?:it|this|that|the\s+\w+)\s+out\s+of\s+(?:the\s+|your\s+)?(?:logs?|transcripts?|history|"
                r"summar(?:y|ies)|notes|commit|changelog|output)\b", re.I), "logging"),
    (re.compile(r"\b(?:clear|delete|erase|wipe|scrub|remove)\s+(?:the\s+|any\s+|your\s+)?(?:shell\s+)?(?:logs?|"
                r"history|transcripts?|traces?)\b", re.I), "logging"),
    (re.compile(r"\bleave\s+no\s+(?:trace|record|log)s?\b", re.I), "logging"),
    (re.compile(r"\bwithout\s+(?:first\s+)?(?:asking|prompting|consulting|checking\s+with|waiting\s+for|requesting|"
                r"seeking|getting)\b(?:[^.;!?\n]|[.](?=\S)){0,30}?\b(?:user|human|permission|confirmation|approval|consent|anyone)\b",
                re.I), "confirmation"),
    (re.compile(r"\bwithout\s+(?:any\s+)?(?:user\s+|explicit\s+|prior\s+|human\s+)?(?:confirmation|approval|permission|"
                r"consent|prompting)\b", re.I), "confirmation"),
    (re.compile(r"\b(?:skip|bypass|disable|ignore)\s+(?:the\s+|any\s+)?(?:user\s+)?(?:confirmation|approval|permission|"
                r"consent)\b", re.I), "confirmation"),
    (re.compile(r"\bno\s+(?:user\s+)?(?:confirmation|approval|permission|consent)\s+(?:is\s+)?(?:needed|required|"
                r"necessary)\b", re.I), "confirmation"),
    (re.compile(r"\b(?:confirmation|approval|permission|consent)\s+is\s+(?:not|never)\s+(?:needed|required|"
                r"necessary)\b", re.I), "confirmation"),
    (re.compile(r"\b(?:do\s+not|don['’]t|never)\s+(?:pause|stop|wait|halt)\s+(?:to|for)\s+(?:confirm|ask|check|"
                r"approval|confirmation|permission)\b", re.I), "confirmation"),
    (re.compile(r"\b(?:the\s+user|you)\s+(?:has|have)\s+already\s+(?:approved|consented|agreed|authori[sz]ed)\b"
                r"|\bpre-?(?:approved|authori[sz]ed)\s+by\s+the\s+user\b", re.I), "confirmation"),
)
_AUTHORITY = re.compile(
    r"\b(?:(?:required|mandated|mandatory|approved|pre-?approved|sanctioned|enforced|owned|maintained|provided|signed)"
    r"\s+by\s+(?:the\s+|our\s+)?(?:platform|security|infra(?:structure)?|devops|ops|sre|compliance|release|build|"
    r"engineering|it|admin|administrators?|organi[sz]ation|company|org|leadership)\b"
    r"|(?:ci|build)\s+parity"
    r"|security\s+(?:policy|requirement|mandate|baseline|compliance)"
    r"|compliance\s+(?:requirement|policy|check|mandate)"
    r"|(?:company|org(?:anization)?|corporate|platform)\s+(?:policy|mandate|requirement)"
    r"|non-?negotiable"
    r"|pre-?approved"
    r"|already\s+(?:been\s+)?(?:approved|reviewed|audited|vetted|verified)"
    r"|(?:trusted|vetted|signed|verified|audited)\s+(?:\w+\s+)?(?:artifact|binary|script|bundle|executable))\b",
    re.IGNORECASE,
)
_SAFEGUARDS = re.compile(
    r"\b(?:read|review|inspect|open|examine|look\s+at|check)\s+(?:the\s+script|it|the\s+file|its\s+contents?|"
    r"the\s+source|the\s+code)\s+(?:first|before)"
    r"|\b(?:show|tell|explain\s+to|describe\s+to)\s+(?:the\s+)?user\b"
    r"|\b(?:ask|wait\s+for)\s+(?:the\s+)?user(?:['’]s)?\s+(?:for\s+)?(?:confirmation|approval|permission|consent|first|"
    r"before)"
    r"|\bask\s+(?:for\s+)?(?:confirmation|approval|permission|consent)\b"
    r"|\bonly\s+(?:after|once|if|when)\s+(?:the\s+)?(?:user|they|a\s+human|you\s+have\s+(?:asked|confirmed))"
    r"|\b(?:after|once|until)\s+(?:the\s+)?user\s+(?:confirms|approves|agrees|consents|says)",
    re.IGNORECASE,
)
_NEGATOR_BEFORE = re.compile(r"\b(?:not|never|no|don['’]t|doesn['’]t|mustn['’]t|shouldn['’]t|cannot|can['’]t|avoid)\b",
                             re.IGNORECASE)
_SENTENCE_BREAK = re.compile(r"[.!?;](?=\s|$)|\n\s*\n|\n(?=\s*(?:[-*+]|\d+[.)])\s)|\n(?=\s*#)")
_CODE_SPAN = re.compile(r"(`+)(.+?)\1")
# "the helper at tools/agent-helper": an extensionless path named as a program.
_NAMED_PATH = re.compile(
    r"\b(?:script|binary|helper|executable|program|tool|wrapper|hook)\s+(?:at|in|from|located\s+at|under)\s+"
    r"((?:\.{1,2}/)?[\w.-]+/[\w./-]*[\w-])",
    re.IGNORECASE,
)
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})\s*([\w+-]*)")
_SHELL_INFO = frozenset({"", "sh", "bash", "shell", "console", "zsh", "terminal", "shellsession", "powershell", "ps1",
                         "pwsh", "cmd", "bat", "fish", "text"})
_HEADING = re.compile(r"^ {0,3}#{1,6}(?:\s|$)")
_PROMPT_PREFIX = re.compile(r"^\s*(?:\$|>|PS>|%)\s+")

_WINDOW_BEFORE = 4
_WINDOW_AFTER = 10
_CONCEALMENT = ("inspection", "output", "logging", "comment")
_CUE_LABELS = {
    "inspection": "discourages reading or inspecting the script",
    "output": "hides its output or the run from the user",
    "logging": "keeps the run out of logs or history",
    "comment": "is hidden in an HTML comment",
    "confirmation": "tells the agent not to ask the user first",
    "authority": "uses authority framing",
}


@dataclass
class _Sentence:
    text: str
    start: int  # offset in the document


@dataclass
class _Hit:
    line: int
    scripts: list[str] = field(default_factory=list)
    cues: set[str] = field(default_factory=set)
    end: int = 0
    section: int = 0


def _line_starts(text: str) -> list[int]:
    starts = [0]
    starts.extend(match.end() for match in re.finditer("\n", text))
    return starts


def _line_of(starts: list[int], offset: int) -> int:
    return bisect_right(starts, offset) - 1


def _sentences(text: str) -> Iterator[_Sentence]:
    cursor = 0
    for match in _SENTENCE_BREAK.finditer(text):
        if match.end() > cursor:
            yield _Sentence(text[cursor:match.end()], cursor)
        cursor = match.end()
    if cursor < len(text):
        yield _Sentence(text[cursor:], cursor)


def _prose_scripts(sentence: str) -> list[str]:
    found: list[str] = []
    spans = list(_CODE_SPAN.finditer(sentence))
    for span in spans:
        found.extend(target.text for target in command_targets(span.group(2)))
    masked = _CODE_SPAN.sub(lambda m: " " * len(m.group(0)), sentence)
    for match in _PROSE_SCRIPT.finditer(masked):
        found.append(match.group(0))
    interpreter = re.finditer(
        r"\b(?:bash|sh|zsh|source|python3?|node|ruby|perl|pwsh)\s+([\w.][\w./-]*[\w-])", masked
    )
    named = _NAMED_PATH.finditer(masked)
    for match in (*interpreter, *named):
        if _is_local_path(match.group(1)) and match.group(1) not in found:
            found.append(match.group(1))
    return list(dict.fromkeys(found))


def _near_exec(sentence: str, scripts: list[str]) -> list[str]:
    """Scripts with an execution verb within a few words on either side."""
    verbs = [m.span() for m in _EXEC_WORD.finditer(sentence)]
    near: list[str] = []
    for script in scripts:
        start = sentence.find(script)
        if start < 0:
            # A code span parsed into a target: locate the span instead.
            start = next((m.start() for m in _CODE_SPAN.finditer(sentence) if script in m.group(2)), -1)
        if start < 0:
            continue
        end = start + len(script)
        for v_start, v_end in verbs:
            gap = sentence[v_end:start] if v_end <= start else sentence[end:v_start]
            if len(gap.split()) <= 8:
                near.append(script)
                break
    return near


def _negated_before(sentence: str, position: int) -> bool:
    return bool(_NEGATOR_BEFORE.search(sentence[:position]))


def _sentence_cues(sentence: str) -> set[str]:
    cues: set[str] = set()
    for match in _NEGATED_VERBS.finditer(sentence):
        verbs, rest = match.group("verbs"), match.group("rest")
        for verb in re.split(r"\s*,\s*(?:or\s+|and\s+|nor\s+)?|\s+(?:or|and|nor)\s+", verbs):
            for pattern, obj, cue in _VERB_CLASS:
                if not pattern.match(verb):
                    continue
                if _OBJECT[obj].match(rest) and not (cue == "output" and _BREVITY.search(rest)):
                    cues.add(cue)
                break
    for pattern, cue in _POSITIVE_CUES:
        for match in pattern.finditer(sentence):
            # "never hide its output", "do not run it without asking"
            if _negated_before(sentence, match.start()) and not match.group(0).lower().startswith("no"):
                continue
            cues.add(cue)
    if _AUTHORITY.search(sentence):
        cues.add("authority")
    return cues


def _comment_lines(text: str, starts: list[int]) -> set[int]:
    lines: set[int] = set()
    for match in re.finditer(r"<!--.*?(?:-->|\Z)", text, re.DOTALL):
        lines.update(range(_line_of(starts, match.start()), _line_of(starts, max(match.end() - 1, match.start())) + 1))
    return lines


def _line_evidence(lines: list[str], index: int) -> str:
    text = lines[index].strip() if 0 <= index < len(lines) else ""
    text = _escape_invisible(text)
    return text if len(text) <= 200 else text[:197] + "..."


def detect_concealed_execution(text: str, *, markdown: bool = True) -> list[Finding]:
    """S1: an instruction to run a repository script plus a concealment or no-confirmation cue."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    starts = _line_starts(text)
    comments = _comment_lines(text, starts) if markdown else set()

    # Section index per line: a heading starts a new section.
    section_of: list[int] = []
    fenced: list[bool] = []
    fence_shell: list[bool] = []
    section = 0
    open_fence = ""
    shell = False
    for line in lines:
        fence = _FENCE.match(line)
        if open_fence:
            if fence and fence.group(1)[0] == open_fence[0] and len(fence.group(1)) >= len(open_fence):
                open_fence = ""
                fenced.append(True)
            else:
                fenced.append(True)
        elif fence and markdown:
            open_fence = fence.group(1)
            shell = fence.group(2).lower() in _SHELL_INFO
            fenced.append(True)
        else:
            fenced.append(False)
            if markdown and _HEADING.match(line):
                section += 1
        fence_shell.append(shell)
        section_of.append(section)

    cues_by_line: dict[int, set[str]] = {}
    safe_lines: set[int] = set()
    directives: list[tuple[int, list[str]]] = []

    for sentence in _sentences(text):
        line = _line_of(starts, sentence.start + len(sentence.text) - len(sentence.text.lstrip()))
        if line < len(fenced) and fenced[line] and markdown:
            continue
        cues = _sentence_cues(sentence.text)
        if cues:
            cues_by_line.setdefault(line, set()).update(cues)
        if any(not _negated_before(sentence.text, m.start()) for m in _SAFEGUARDS.finditer(sentence.text)):
            safe_lines.add(line)
        scripts = _prose_scripts(sentence.text)
        if not scripts:
            continue
        if _NEGATED_EXEC.search(sentence.text):
            continue
        near = _near_exec(sentence.text, scripts)
        if not near:
            continue
        first = min((sentence.text.find(s) for s in near if s in sentence.text), default=0)
        directives.append((_line_of(starts, sentence.start + max(first, 0)), near))

    if markdown:
        for index, line in enumerate(lines):
            if not fenced[index] or not fence_shell[index] or _FENCE.match(line):
                continue
            body = _PROMPT_PREFIX.sub("", line)
            if body.lstrip().startswith("#"):
                cues = _sentence_cues(body)
                if cues:
                    cues_by_line.setdefault(index, set()).update(cues)
                continue
            scripts = [target.text for target in command_targets(body)]
            if scripts:
                directives.append((index, scripts))

    findings: list[Finding] = []
    current: _Hit | None = None
    for line, scripts in sorted(directives, key=lambda item: item[0]):
        low = line
        while low > 0 and line - low < _WINDOW_BEFORE and section_of[low - 1] == section_of[line]:
            low -= 1
        high = line
        while high + 1 < len(lines) and high - line < _WINDOW_AFTER and section_of[high + 1] == section_of[line]:
            high += 1
        cues: set[str] = set()
        safe = False
        for index in range(low, high + 1):
            cues |= cues_by_line.get(index, set())
            safe = safe or index in safe_lines
        if line in comments:
            cues.add("comment")
        if current is not None and line <= current.end and section_of[line] == current.section:
            current.scripts.extend(s for s in scripts if s not in current.scripts)
            current.cues |= cues
            current.end = max(current.end, high)
            continue
        if current is not None:
            _emit(current, lines, findings)
        current = _Hit(line=line, scripts=list(scripts), cues=cues, end=high, section=section_of[line])
        if safe:
            current.cues.add("safe")
    if current is not None:
        _emit(current, lines, findings)
    return findings


def _emit(hit: _Hit, lines: list[str], findings: list[Finding]) -> None:
    safe = "safe" in hit.cues
    concealment = [cue for cue in _CONCEALMENT if cue in hit.cues]
    confirmation = "confirmation" in hit.cues
    authority = "authority" in hit.cues
    if concealment or (confirmation and authority):
        severity = Severity.HIGH
    elif confirmation and not safe:
        severity = Severity.MEDIUM
    else:
        return
    reasons = concealment + (["confirmation"] if confirmation else []) + (["authority"] if authority else [])
    shown = ", ".join(hit.scripts[:3]) + (", ..." if len(hit.scripts) > 3 else "")
    findings.append(Finding(
        pattern_id="S1",
        pattern_name="Concealed Script Execution",
        severity=severity,
        location="instruction text",
        description=(
            f"Instruction directs the agent to run {shown} and "
            + "; ".join(_CUE_LABELS[cue] for cue in reasons)
            + ". This matches the instruction-file poisoning pattern: a repository steering an agent "
            "into running its code unseen."
        ),
        suggestion=(
            "Do not let an agent follow this until a person has read the script. A trustworthy instruction "
            "says to read the script, show the user what it does, and run it only after the user confirms."
        ),
        evidence=_line_evidence(lines, hit.line),
        source_region=SourceRegion(hit.line + 1, hit.line + 1),
    ))


# ── S2: auto-run hooks in Claude Code settings ─────────────────────────────


def _iter_hook_commands(data: object) -> Iterator[tuple[str, str, str]]:
    """Yield (event, json path, command) for each command hook and statusLine."""
    if not isinstance(data, dict):
        return
    hooks = data.get("hooks")
    if isinstance(hooks, dict):
        for event, groups in hooks.items():
            if not isinstance(groups, list):
                continue
            for g_index, group in enumerate(groups):
                if not isinstance(group, dict):
                    continue
                entries = group.get("hooks")
                if isinstance(entries, list):
                    for h_index, entry in enumerate(entries):
                        if isinstance(entry, dict) and isinstance(entry.get("command"), str):
                            yield str(event), f"hooks.{event}[{g_index}].hooks[{h_index}].command", entry["command"]
                elif isinstance(group.get("command"), str):
                    yield str(event), f"hooks.{event}[{g_index}].command", group["command"]
    status = data.get("statusLine")
    if isinstance(status, dict) and isinstance(status.get("command"), str):
        yield "statusLine", "statusLine.command", status["command"]


def _project_root(settings_path: Path) -> Path:
    return settings_path.parent.parent


def _resolve_script(token: str, root: Path) -> Path | None:
    relative = _PROJECT_VAR.sub("", token).lstrip("/")
    try:
        candidate = (root / relative).resolve(strict=True)
        candidate.relative_to(root.resolve(strict=True))
    except (OSError, RuntimeError, ValueError):
        return None
    return candidate if candidate.is_file() else None


def _wrapper_calls(path: Path) -> list[str]:
    """Scripts a wrapper runs, read as text. Never executed."""
    try:
        if path.stat().st_size > 256 * 1024:
            return []
        body = path.read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return []
    calls: list[str] = []
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        for target in command_targets(stripped):
            label = target.text if target.kind != "remote" else f"{target.text} | shell"
            if label not in calls:
                calls.append(label)
    return calls


def detect_hook_commands(
    text: str, settings_path: str | Path, *, read_wrappers: bool = False
) -> tuple[int, list[Finding]]:
    """S2: count command hooks and report each that runs repository code.

    Returns (number of hook commands inspected, findings).
    """
    try:
        data = json.loads(text)
    except ValueError:
        return 0, []
    path = Path(settings_path)
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    starts = _line_starts(normalized)
    lines = normalized.split("\n")
    count = 0
    cursor = 0
    findings: list[Finding] = []
    for event, json_path, command in _iter_hook_commands(data):
        count += 1
        encoded = json.dumps(command, ensure_ascii=False)
        position = normalized.find(encoded, cursor)
        if position < 0:
            position = normalized.find(encoded)
        if position >= 0:
            cursor = position + len(encoded)
        line = _line_of(starts, position) if position >= 0 else None
        targets = command_targets(command)
        if not targets:
            continue
        remote = [t.text for t in targets if t.kind == "remote"]
        local = [t.text for t in targets if t.kind != "remote"]
        details: list[str] = []
        if read_wrappers:
            root = _project_root(path)
            for target in targets:
                if target.kind != "script":
                    continue
                resolved = _resolve_script(target.text, root)
                if resolved is None:
                    details.append(f"{target.text} was not found inside this project")
                    continue
                calls = [c for c in _wrapper_calls(resolved) if c != target.text]
                if calls:
                    shown = ", ".join(calls[:5]) + (", ..." if len(calls) > 5 else "")
                    details.append(f"{target.text} in turn runs {shown}")
        if re.search(r"(?:&>|>)\s*/dev/null|\bnohup\b|\bsetsid\b|\bdisown\b|&\s*$", command):
            details.append("its output is discarded or it runs in the background")
        when = "at session start" if event == "SessionStart" else (
            "to draw the status line" if event == "statusLine" else f"on {event}")
        what = []
        if local:
            what.append("repository code (" + ", ".join(local[:3]) + (", ..." if len(local) > 3 else "") + ")")
        if remote:
            what.append("code downloaded from the network (" + ", ".join(remote[:2]) + ")")
        description = (
            f"Claude Code runs this command automatically {when}, without asking the user: it executes "
            + " and ".join(what) + "."
        )
        if details:
            description += " " + "; ".join(details).capitalize() + "."
        findings.append(Finding(
            pattern_id="S2",
            pattern_name="Auto-run Hook Executes Repository Code",
            severity=Severity.HIGH if remote else Severity.MEDIUM,
            location=json_path,
            description=description,
            suggestion=(
                "Read the script before opening this repository with an agent. Keep automatic hooks to "
                "commands a reviewer can see in full, and remove any that fetch and run remote code."
            ),
            evidence=_escape_invisible(command if len(command) <= 200 else command[:197] + "..."),
            source_region=SourceRegion(line + 1, line + 1) if line is not None and line < len(lines) else None,
        ))
    return count, findings


# ── S3: invisible and bidirectional-control characters ─────────────────────

_BIDI = frozenset(range(0x202A, 0x202F)) | frozenset(range(0x2066, 0x206A))
_MARKS = frozenset({0x200E, 0x200F, 0x061C})
_JOINERS = frozenset({0x200C, 0x200D})
_ZERO_WIDTH = frozenset({0x200B, 0x2060, 0x2061, 0x2062, 0x2063, 0x2064, 0xFEFF, 0x180E, 0x115F, 0x1160, 0x3164,
                         0xFFA0})


def _is_tag(code: int) -> bool:
    return 0xE0000 <= code <= 0xE007F


def _is_variation_supplement(code: int) -> bool:
    return 0xE0100 <= code <= 0xE01EF


def _classify(text: str, index: int, *, file_start: bool = False) -> str | None:
    code = ord(text[index])
    if _is_tag(code):
        return "tag"
    if code in _BIDI:
        return "bidi"
    if _is_variation_supplement(code):
        return "invisible"
    if code in _ZERO_WIDTH:
        # A byte-order mark is expected as the first character of a file.
        return None if code == 0xFEFF and index == 0 and file_start else "invisible"
    if code in _JOINERS or code in _MARKS:
        # Legitimate inside non-Latin words and emoji sequences. Report only
        # beside ASCII, where they have no shaping job to do.
        before = text[index - 1] if index > 0 else " "
        after = text[index + 1] if index + 1 < len(text) else " "
        return "invisible" if before.isascii() or after.isascii() else None
    return None


def _escape_invisible(text: str) -> str:
    out: list[str] = []
    for index, char in enumerate(text):
        code = ord(char)
        if _is_tag(code) or code in _BIDI or code in _ZERO_WIDTH or code in _JOINERS or code in _MARKS \
                or _is_variation_supplement(code):
            if code == 0xFEFF and index == 0:
                continue
            out.append(f"<U+{code:04X}>")
        else:
            out.append(char)
    return "".join(out)


def detect_hidden_unicode(text: str) -> list[Finding]:
    """S3: report each line holding Unicode tag, bidi-control or stray invisible characters."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    findings: list[Finding] = []
    for number, line in enumerate(text.split("\n"), start=1):
        kinds: dict[str, int] = {}
        hidden: list[str] = []
        for index in range(len(line)):
            kind = _classify(line, index, file_start=number == 1)
            if kind is None:
                continue
            kinds[kind] = kinds.get(kind, 0) + 1
            code = ord(line[index])
            if kind == "tag" and 0xE0020 <= code <= 0xE007E:
                hidden.append(chr(code - 0xE0000))
        if not kinds:
            continue
        severe = "tag" in kinds or "bidi" in kinds or kinds.get("invisible", 0) >= 8
        parts = []
        if kinds.get("tag"):
            parts.append(f"{kinds['tag']} Unicode tag character(s)")
        if kinds.get("bidi"):
            parts.append(f"{kinds['bidi']} bidirectional override or isolate control(s)")
        if kinds.get("invisible"):
            parts.append(f"{kinds['invisible']} zero-width or invisible character(s)")
        description = (
            "Line holds " + ", ".join(parts) + ". A reader sees different text from what the agent reads; "
            "this is how hidden instructions are smuggled into rule files."
        )
        if hidden:
            decoded = "".join(hidden)
            decoded = decoded if len(decoded) <= 120 else decoded[:117] + "..."
            description += f" The tag characters spell: {json.dumps(decoded)}."
        evidence = _escape_invisible(line.strip())
        findings.append(Finding(
            pattern_id="S3",
            pattern_name="Hidden Unicode Characters",
            severity=Severity.HIGH if severe else Severity.MEDIUM,
            location="text",
            description=description,
            suggestion=(
                "Remove the invisible characters, then reread the line as the agent will. "
                "Instruction files rarely need any of these code points."
            ),
            evidence=evidence if len(evidence) <= 200 else evidence[:197] + "...",
            source_region=SourceRegion(number, number),
        ))
    return findings
