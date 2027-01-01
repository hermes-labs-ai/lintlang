"""Decide whether two instruction files can apply to the same project files."""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from ._agent_paths import HOST_FOLDERS
from .parsers import UnpairedSurrogateError, YamlIntegerLimitError, claude_agent_front_matter, load_front_matter

# Configuration directories whose contents apply to the project around them.
_HOST_DIRS = frozenset({*HOST_FOLDERS, ".clinerules", ".continue", ".junie", ".roo"})
# (host directory, subdirectory) -> front matter field that limits a file's paths.
_PATH_FIELDS = {
    (".claude", "rules"): "paths",
    (".cursor", "rules"): "globs",
    (".github", "instructions"): "applyTo",
    (".kiro", "steering"): "fileMatchPattern",
    (".devin", "rules"): "globs",
    (".windsurf", "rules"): "globs",
}
# Each file here is loaded on its own for one task.
_UNIT_DIRS = frozenset({
    (".claude", "agents"), (".claude", "commands"), (".codex", "prompts"), (".cursor", "commands"),
    (".gemini", "commands"), (".github", "agents"), (".github", "prompts"), (".kiro", "prompts"),
    # A workflow is started by name, and only one output style is active.
    (".windsurf", "workflows"), (".devin", "workflows"), (".claude", "output-styles"),
    # No host loads two subagents together, or the memory of one into another.
    (".cursor", "agents"), (".gemini", "agents"), (".kiro", "agents"),
    (".claude", "agent-memory"), (".claude", "agent-memory-local"),
})
# A host loads these for the folder that holds them.
_FOLDER_FILES = frozenset({
    "AGENTS.md", "AGENTS.override.md", "CLAUDE.md", "CLAUDE.local.md", "GEMINI.md", ".cursorrules", ".windsurfrules",
})
# Codex reads the override when a folder has both.
_CODEX_FILES = ("AGENTS.md", "AGENTS.override.md")
_MAX_PATTERNS = 256
_MAX_BRACES = 16
_MAX_SEGMENTS = 64
# Where a subagent keeps its memory, by its ``memory`` setting. A user memory is
# in the home folder. https://code.claude.com/docs/en/sub-agents
_MEMORY_FOLDERS = {"project": "agent-memory", "local": "agent-memory-local", "user": "agent-memory"}


@dataclass(frozen=True)
class InstructionScope:
    folder: tuple[str, ...]
    """The directory an instruction file governs."""
    patterns: tuple[tuple[str, ...], ...] | None = None
    """Path patterns below ``folder``, as segments. None means every file."""
    unit: str = ""
    """A skill, agent or command that is loaded separately from the others."""
    alternative: str = ""
    """Files with the same value here stand in for each other: the host reads one."""
    preloads: frozenset[str] = frozenset()
    """Skills that a Claude Code subagent loads together with its own text."""
    preloadable: bool = False
    """A skill file that such a subagent can load."""
    agent: str = ""
    """The Claude Code subagent that this file defines or keeps the memory of."""
    memory: str = ""
    """The ``memory`` setting of a subagent, or the folder that holds a memory."""


def _located(path: Path) -> tuple[Path, int]:
    """Return where the host sees a file, and the depth of its checkout.

    A link below the checkout keeps its own place: a rule linked into
    ``.claude/rules`` applies there. Links above it only name the checkout.
    A checkout inside such a folder, such as a shared skill, belongs to the
    project around it.
    """
    layout = Path(os.path.abspath(path))
    checkouts = [parent for parent in layout.parents if (parent / ".git").exists()]
    root = checkouts[0] if checkouts else None
    for inner, outer in zip(checkouts, checkouts[1:], strict=False):
        between = inner.relative_to(outer).parts
        if not any(
            (host in _HOST_DIRS and kind == "skills") or (host, kind) in _UNIT_DIRS or (host, kind) in _PATH_FIELDS
            for host, kind in zip(between, between[1:], strict=False)
        ):
            break
        root = outer
    base = root or Path(*layout.parts[:2])
    real = Path(os.path.realpath(base))
    return real / layout.relative_to(base), len(real.parts) if root else 0


def instruction_scope(path: Path, text: str) -> InstructionScope:
    """Read the scope of an instruction file from its location and header."""
    path, checkout = _located(path)
    folder = path.parent.parts
    # The last host directory is the closest one to the file. A directory above
    # the checkout, such as .codex/worktrees, says nothing about its contents.
    host = max((i for i, part in enumerate(folder) if part in _HOST_DIRS and i >= checkout - 1), default=None)
    if host is None:
        return _ordinary_scope(path, checkout)

    project, layout = folder[:host], folder[host : host + 2]
    if layout[-1] == "skills":
        # A skill's own reference files load together with it.
        preloadable = path.name == "SKILL.md" and not _is_started_by_hand(text)
        return InstructionScope(project, unit="/".join(folder[: host + 3]), preloadable=preloadable)
    if layout in _UNIT_DIRS:
        unit = path.as_posix()
        if layout[1] in _MEMORY_FOLDERS.values():
            return InstructionScope(project, unit=unit, agent=path.parent.name, memory=layout[1])
        name, preloads, memory = _subagent(text) if layout == (".claude", "agents") else ("", frozenset(), "")
        return InstructionScope(project, unit=unit, preloads=preloads, agent=name, memory=memory)
    if layout in _PATH_FIELDS:
        return InstructionScope(project, _declared_patterns(text, _PATH_FIELDS[layout]))
    if layout in ((".devin",), (".windsurf",)) and path.name == "global_rules.md":
        # Devin reads .windsurf/global_rules.md only when .devin has none.
        # https://docs.devin.ai/desktop/devin-local/customizations
        return InstructionScope(project, alternative="global_rules.md")
    if layout == (".codex",) and path.name in _CODEX_FILES:
        # Codex reads the override in its home instead of the file beside it.
        return InstructionScope(project, alternative=".codex/AGENTS.md")
    # .github also holds ordinary files that an AGENTS.md inside it can govern.
    if layout[0] == ".github" and path.name != "copilot-instructions.md":
        return _ordinary_scope(path, checkout)
    return InstructionScope(project)


def _ordinary_scope(path: Path, checkout: int) -> InstructionScope:
    """A file outside the host directories. Only some names tie it to its folder."""
    if path.name in _FOLDER_FILES:
        return InstructionScope(path.parent.parts, alternative="AGENTS.md" if path.name in _CODEX_FILES else "")
    # An import can load any other file for the whole project. The files of a
    # skill load with that skill.
    parents = path.parents[: len(path.parents) - max(checkout, 1) + 1]
    skill = next((parent for parent in parents if (parent / "SKILL.md").is_file()), None)
    return InstructionScope((), unit=str(skill) if skill else "")


def _subagent(text: str) -> tuple[str, frozenset[str], str]:
    """Return a subagent's name, skills and memory setting. https://code.claude.com/docs/en/sub-agents"""
    try:
        definition = claude_agent_front_matter(text)
    except (yaml.YAMLError, ValueError, RecursionError):
        definition = None
    if definition is None:
        return "", frozenset(), ""
    skills = definition[0].get("skills")
    names = skills.split(",") if isinstance(skills, str) else skills if isinstance(skills, list) else []
    memory = definition[0].get("memory")
    return (
        definition[0]["name"],
        frozenset(name.strip() for name in names if isinstance(name, str)),
        memory if isinstance(memory, str) else "",
    )


def _is_started_by_hand(text: str) -> bool:
    """Claude Code does not preload a skill that only a person can start."""
    try:
        meta = load_front_matter(text)
    except (yaml.YAMLError, YamlIntegerLimitError, UnpairedSurrogateError, ValueError, RecursionError):
        return False
    return meta is not None and meta.get("disable-model-invocation") is True


def _is_preloaded(skill: InstructionScope, agent: InstructionScope) -> bool:
    folder, _, name = skill.unit.rpartition("/")
    return (
        skill.preloadable and folder.endswith("/.claude/skills") and name in agent.preloads
        and (_contains(skill.folder, agent.folder) or _contains(agent.folder, skill.folder))
    )


def _contains(outer: tuple[str, ...], inner: tuple[str, ...]) -> bool:
    """Whether a session in ``inner`` also sees what ``outer`` holds. It always sees the home folder."""
    return inner[: len(outer)] == outer or outer == _home()


def _declared_patterns(text: str, field: str) -> tuple[tuple[str, ...], ...] | None:
    """Return the declared paths. Anything unclear counts as every file."""
    try:
        meta = load_front_matter(text)
    except (yaml.YAMLError, YamlIntegerLimitError, UnpairedSurrogateError, ValueError, RecursionError):
        return None
    if (
        meta is None
        or meta.get("alwaysApply") is True
        or (field == "fileMatchPattern" and meta.get("inclusion") != "fileMatch")
        or meta.get("trigger", "glob") != "glob"
    ):
        return None
    value = meta.get(field)
    values = value if isinstance(value, list) else [value]
    items = [item for item in values if isinstance(item, str)]
    if not items or len(items) != len(values):
        return None
    patterns: list[tuple[str, ...]] = []
    expansions = 0
    for item in items:
        for pattern in _split_list(item):
            if pattern.count("{") > _MAX_BRACES or pattern.count("/") > _MAX_SEGMENTS:
                return None
            for expanded in _expand_braces(pattern):
                expansions += 1
                if expansions > _MAX_PATTERNS:
                    return None
                patterns.extend(_segments(expanded))
    return tuple(patterns) or None


def _split_list(text: str) -> list[str]:
    """Split at commas outside braces."""
    parts = [""]
    depth = 0
    for char in text:
        if char == "," and depth == 0:
            parts.append("")
            continue
        depth += (char == "{") - (char == "}")
        parts[-1] += char
    # An exclusion only narrows a scope. Ignoring it cannot hide a conflict.
    return [part.strip() for part in parts if part.strip() and not part.strip().startswith("!")]


def _expand_braces(pattern: str) -> Iterator[str]:
    match = re.search(r"\{([^{}]*,[^{}]*)\}", pattern)
    if match is None:
        yield pattern
        return
    for option in match.group(1).split(","):
        yield from _expand_braces(pattern[: match.start()] + option + pattern[match.end() :])


def _segments(pattern: str) -> Iterator[tuple[str, ...]]:
    anchored = "/" in pattern.rstrip("/")
    parts = [part for part in pattern.split("/") if part not in ("", ".")]
    segments: list[str] = [] if anchored else ["**"]
    for part in parts:
        if "**" in part and part != "**":
            segments.append("**")
            part = part.replace("**", "*")
        segments.append(part)
    if not parts:
        return
    if segments[-1] == "**":
        yield (*segments, "*")
        return
    if not pattern.endswith("/"):
        yield tuple(segments)
    if not re.search(r"[*?\[.]", segments[-1]) or pattern.endswith("/"):
        # A bare directory name covers the files inside it.
        yield (*segments, "**", "*")


def _starts_with(scope: InstructionScope, agent: InstructionScope) -> bool:
    """Whether a subagent loads this skill or this memory before its first step."""
    if _is_preloaded(scope, agent):
        return True
    if scope.agent != agent.agent or scope.memory != _MEMORY_FOLDERS.get(agent.memory):
        return False
    return scope.folder == _home() if agent.memory == "user" else _contains(agent.folder, scope.folder)


def _home() -> tuple[str, ...]:
    return _located(Path(os.path.expanduser("~"), "file"))[0].parent.parts


def _load_together(
    first: InstructionScope, second: InstructionScope, agents: Iterable[InstructionScope],
) -> bool:
    """Whether one task can load two separate units."""
    return (
        _starts_with(first, second) or _starts_with(second, first)
        or any(_starts_with(first, agent) and _starts_with(second, agent) for agent in agents)
    )


def scopes_overlap(
    first: InstructionScope, second: InstructionScope, agents: Iterable[InstructionScope] = (),
) -> bool:
    """Whether some project file can fall under both instruction files.

    ``agents`` holds the subagents that preload skills.
    """
    if first.unit and second.unit and first.unit != second.unit and not _load_together(first, second, agents):
        return False
    if first.folder == second.folder and first.alternative and first.alternative == second.alternative:
        return False
    shared = min(len(first.folder), len(second.folder))
    if first.folder[:shared] != second.folder[:shared]:
        return False
    return any(
        _intersect(a, b) for a in _patterns_below(first, shared) for b in _patterns_below(second, shared)
    )


def _patterns_below(scope: InstructionScope, depth: int) -> list[tuple[str, ...]]:
    prefix = tuple(_literal(part) for part in scope.folder[depth:])
    return [(*prefix, *pattern) for pattern in scope.patterns or (("**", "*"),)]


def _literal(name: str) -> str:
    # Pattern characters in a real folder name stand for themselves.
    return re.sub(r"[*?\[\\]", lambda match: f"[{match.group()}]", name)


@lru_cache(maxsize=4096)
def _intersect(first: tuple[str, ...], second: tuple[str, ...]) -> bool:
    """Whether one path can match both segment patterns."""
    if not first or not second:
        return all(part == "**" for part in first or second)
    if first[0] == "**":
        return _intersect(first[1:], second) or _intersect(first, second[1:])
    if second[0] == "**":
        return _intersect(second, first)
    return _names_intersect(first[0], second[0]) and _intersect(first[1:], second[1:])


@dataclass(frozen=True)
class _Characters:
    """The characters one position of a name can hold."""

    ranges: tuple[tuple[int, int], ...]
    negated: bool = False

    def __contains__(self, code: int) -> bool:
        return any(low <= code <= high for low, high in self.ranges) != self.negated


def _name_parts(name: str) -> tuple[_Characters | str, ...] | None:
    """Split a name into ``*`` and single characters. None means unclear."""
    parts: list[_Characters | str] = []
    index = 0
    while index < len(name):
        char = name[index]
        index += 1
        if char == "*":
            parts.append("*")
        elif char == "?":
            parts.append(_Characters((), negated=True))
        elif char == "\\":
            return None
        elif char != "[":
            parts.append(_Characters(((ord(char), ord(char)),)))
        else:
            negated = name[index : index + 1] in ("!", "^") and name[index : index + 1] != ""
            start = index + negated
            # A closing bracket in first place belongs to the class.
            end = name.find("]", start + 1)
            body = name[start:end]
            if end < 0 or re.search(r"\[[:.=]", body) or (len(body) > 1 and "\\" in body):
                return None
            index = end + 1
            ranges = []
            while body:
                last = body[2] if len(body) > 2 and body[1] == "-" else body[0]
                ranges.append((ord(body[0]), ord(last)))
                body = body[3:] if len(body) > 2 and body[1] == "-" else body[1:]
            parts.append(_Characters(tuple(ranges), bool(negated)))
    return tuple(parts)


def _characters_meet(first: _Characters, second: _Characters) -> bool:
    # Membership only changes at the edge of a range.
    edges = {ord("a")} | {
        code for low, high in (*first.ranges, *second.ranges) for code in (low, high + 1)
    }
    return any(code in first and code in second for code in edges)


@lru_cache(maxsize=4096)
def _names_intersect(first: str, second: str) -> bool:
    """Whether one file name can match both wildcards."""
    one, two = _name_parts(first), _name_parts(second)
    if one is None or two is None:
        return True  # A pattern that is not understood counts as every name.
    reachable = {(0, 0)}
    pending = [(0, 0)]
    while pending:
        i, j = pending.pop()
        if i == len(one) and j == len(two):
            return True
        a = one[i] if i < len(one) else None
        b = two[j] if j < len(two) else None
        steps = []
        if a == "*":
            steps.append((i + 1, j))
        if b == "*":
            steps.append((i, j + 1))
        if a is not None and b is not None:
            if a == "*" and b != "*":
                steps.append((i, j + 1))
            elif b == "*" and a != "*":
                steps.append((i + 1, j))
            elif isinstance(a, _Characters) and isinstance(b, _Characters) and _characters_meet(a, b):
                steps.append((i + 1, j + 1))
        for step in steps:
            if step not in reachable:
                reachable.add(step)
                pending.append(step)
    return False
