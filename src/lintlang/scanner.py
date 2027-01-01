"""Core scanning engine — HERM v1.1 hermeneutical scoring + structural detectors."""

from __future__ import annotations

import json
import os
import re
import stat
from collections.abc import Callable, Container, Iterator
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import yaml

from ._agent_paths import is_authored_folder, is_listed, is_unsupported
from ._imports import ROOT_FILES, imported_files
from .herm import HermResult, score_text
from .parsers import is_claude_agent_path, is_claude_rule_path, is_copilot_agent_path, parse_source, read_file_text
from .patterns import PATTERNS, AgentConfig, Finding, SourceRegion, _reference_batch, is_localization_reference

# The VS Code bridge calls scan_file and consumes SARIF from this package.
# Keep the protocol independent of package releases. Incompatible bridge
# changes need a new number and a corresponding extension update.
EDITOR_SCAN_PROTOCOL = 1

# Pipeline detectors (P-series) — registered lazily to avoid circular imports
_PIPELINE_DETECTORS_LOADED = False

# H1, H3 and H7 do not run against extracted Python prompts. Tool
# literals get their own H1 and H3 pass in _scan_python_extraction.
PYTHON_EXTRACTION_EXCLUDED_PATTERNS = frozenset({"H1", "H3", "H7"})

# Files that are never agent configs — skip during directory scans
NON_PROMPT_FILENAMES = {
    "changelog.md",
    "changes.md",
    "history.md",
    "readme.md",
    "readme.txt",
    "contributing.md",
    "contributors.md",
    "code_of_conduct.md",
    "conduct.md",
    "security.md",
    "security.txt",
    "license.md",
    "license.txt",
    "license",
    "authors.md",
    "authors.txt",
    "thanks.md",
    "acknowledgments.md",
    "funding.md",
    "sponsors.md",
    "todo.md",
    "todo.txt",
    "requirements.txt",
    "setup.cfg",
    "manifest.in",
    "sources.txt",
    "dependency_links.txt",
    "top_level.txt",
    "requires.txt",
}

# Regex patterns for filenames that are clearly non-prompt
NON_PROMPT_PATTERNS = [
    re.compile(r"^changelog", re.I),
    re.compile(r"^readme", re.I),
    re.compile(r"^license", re.I),
    re.compile(r"^contributing", re.I),
    re.compile(r"^code.of.conduct", re.I),
    re.compile(r"^security", re.I),
    re.compile(r"licen[sc]e|(?:^|[-_.])ofl(?:[-_.]|$)|^notice|third[-_ ]?party|^copying|^patents|^pull_request_template", re.I),
]

# Directory paths that indicate non-prompt content
NON_PROMPT_DIRS = {
    "egg-info",
    ".pytest_cache",
    "node_modules",
    "__pycache__",
    ".git",
    ".tox",
    ".venv",
    "venv",
    "site-packages",
    "__pypackages__",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
    "htmlcov",
    "issue_template",
    "pull_request_template",
}


def _is_non_prompt_file(filepath: Path) -> bool:
    """Heuristic: is this file clearly NOT an agent prompt/config?"""
    name_lower = filepath.name.lower()

    # Check exact filename matches
    if name_lower in NON_PROMPT_FILENAMES:
        return True

    # Check filename patterns
    return any(pattern.match(name_lower) for pattern in NON_PROMPT_PATTERNS)


def _is_pruned_directory(folder: Path) -> bool:
    """Build output, dependencies and caches, except inside an agent's folders."""
    name = folder.name.lower()
    return (name in NON_PROMPT_DIRS or name.endswith(".egg-info")) and not is_authored_folder(folder)


def _glob_to_regex(pattern: str) -> re.Pattern | None:
    """Compile one gitignore-style glob into an anchored regex.

    Translated in a single pass over the pattern rather than by sequential
    string replacement. Substituting ``**/`` with a regex fragment first and
    then rewriting every remaining ``*`` and ``?`` also rewrote that fragment's
    own metacharacters, which silently turned the optional ``(.*/)?`` into a
    mandatory group — so ``**/*.md`` matched ``docs/a.md`` but not a
    root-level ``a.md``.

    The result is anchored, because an unanchored search made ``docs/**``
    match ``notdocs/a.md`` and ``*.md`` match ``myfoo.md.bak``. Following
    gitignore, a pattern containing no ``/`` matches at any depth, so
    ``CHANGELOG.md`` and ``*.md`` keep excluding nested files as before.

    Also following gitignore, a trailing ``/`` names a directory and filters
    everything below it (``charts/``), and a leading ``/`` anchors the pattern
    to the scan directory. Both forms used to compile to a pattern no relative
    file path can match, so they silently filtered nothing.
    """
    directory = pattern.endswith("/")
    anchored = "/" in pattern.rstrip("/")
    pattern = pattern.strip("/")
    if not pattern:
        return None
    parts: list[str] = []
    index = 0
    while index < len(pattern):
        if pattern.startswith("**/", index):
            parts.append("(?:[^/]+/)*")
            index += 3
        elif pattern.startswith("**", index):
            parts.append(".*")
            index += 2
        elif pattern[index] == "*":
            parts.append("[^/]*")
            index += 1
        elif pattern[index] == "?":
            parts.append("[^/]")
            index += 1
        else:
            parts.append(re.escape(pattern[index]))
            index += 1

    body = "".join(parts)
    prefix = "" if anchored else "(?:.*/)?"
    suffix = "/.*" if directory else ""
    try:
        return re.compile(rf"\A{prefix}{body}{suffix}\Z")
    except re.error:
        return None


def _matches(filepath: Path, base_dir: Path, patterns: list[re.Pattern]) -> bool:
    """Check if filepath, relative to base_dir, matches any compiled pattern."""
    if not patterns:
        return False
    try:
        relative = filepath.relative_to(base_dir).as_posix()
    except ValueError:
        relative = filepath.as_posix()
    return any(p.search(relative) for p in patterns)


@dataclass
class _InputFilter:
    root: Path
    files: list[re.Pattern]
    subtrees: list[re.Pattern]

    def __call__(self, path: Path) -> bool:
        return _matches(path, self.root, self.files)

    def excludes_directory(self, path: Path) -> bool:
        # Only an explicit subtree glob can prove that *every* descendant
        # is excluded. A match for a file or for one extension cannot.
        relative = path.relative_to(self.root).as_posix() + "/"
        return any(pattern.search(relative) for pattern in self.subtrees)


def build_input_filter(base_dir: Path, exclude: list[str] | None = None) -> _InputFilter:
    """Compile the same file and subtree exclusions for scans and discovery."""
    ignore_file = base_dir / ".lintlangignore"
    try:
        text = read_file_text(ignore_file)
    except FileNotFoundError:
        # A missing shared ignore target is a broken selection policy.
        if ignore_file.is_symlink():
            raise
        text = ""

    rules = [line.strip() for line in text.removeprefix("\ufeff").splitlines()]
    patterns = [line for line in rules if line and not line.startswith("#")]
    patterns.extend(exclude or [])
    result = _InputFilter(base_dir, [], [])
    for pattern in patterns:
        compiled = _glob_to_regex(pattern)
        if compiled is not None:
            result.files.append(compiled)
            if pattern.endswith(("/", "/**", "/**/*")):
                result.subtrees.append(compiled)
    return result


def _walk_symlink(path: Path, onerror: Callable[[OSError], None] | None) -> bool | None:
    """Return None when a listed entry cannot be inspected, even on Python 3.14."""
    try:
        metadata = path.lstat()
        # Windows junctions redirect directory walks but do not have
        # symlink mode. Other reparse tags can be ordinary local entries.
        mount_tag = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", None)
        return stat.S_ISLNK(metadata.st_mode) or (
            mount_tag is not None and getattr(metadata, "st_reparse_tag", None) == mount_tag
        )
    except OSError as error:
        if onerror is not None:
            onerror(error)
        elif not isinstance(error, FileNotFoundError):
            raise
        return None


@dataclass
class ScanResult:
    """Combined HERM score + structural findings for a file."""

    file: str
    score: float  # HERM hermeneutical score (0-100)
    herm: HermResult  # Full HERM result
    structural_findings: list[Finding] = field(default_factory=list)
    input_error: str | None = None  # Fatal load/parse failure, separate from lint severity
    inspected: dict[str, int] = field(default_factory=dict)
    """What the scan actually read: counts of tools, prompts, messages, schemas.

    A verdict only covers this content. It is reported beside every verdict so a
    clean result on an unread file cannot look like a clean result on a read one."""
    notes: list[str] = field(default_factory=list)
    """Coverage notices: tool-like content the parser saw and did not inspect."""
    skipped: str | None = None
    """Why nothing was inspected, when nothing was (never a PASS)."""

    def __post_init__(self) -> None:
        # Internal provenance, kept outside the public dataclass fields.
        # Decoding or parsing failed, as opposed to reading or checking.
        self.unparseable = False
        # A problem with a server that a host starts from this file. It is
        # listed in ``notes`` but does not mean that content was missed.
        self.server_note = ""


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" + ("" if count == 1 else "s")


def describe_inspected(inspected: dict[str, int]) -> str:
    """One line naming what a verdict covers, e.g. '12 tools (11 described, 12 with a schema)'."""
    parts: list[str] = []
    tools = inspected.get("tools", 0)
    if tools:
        parts.append(
            f"{_plural(tools, 'tool')} ({inspected.get('tools_described', 0)} described, "
            f"{inspected.get('tools_with_schema', 0)} with a schema)"
        )
    if inspected.get("skill_description"):
        parts.append("skill front matter")
    if inspected.get("agent_description"):
        parts.append("Copilot agent description")
    if inspected.get("system_prompt"):
        parts.append("system prompt")
    if inspected.get("nested_prompts"):
        parts.append(_plural(inspected["nested_prompts"], "prompt") + " under nested keys")
    if inspected.get("instructions"):
        parts.append(f"instruction text ({_plural(inspected.get('lines', 0), 'line')})")
    if inspected.get("messages"):
        parts.append(_plural(inspected["messages"], "message"))
    if inspected.get("schemas"):
        parts.append(_plural(inspected["schemas"], "output schema"))
    if inspected.get("python_prompts"):
        parts.append(_plural(inspected["python_prompts"], "embedded prompt"))
    if inspected.get("python_thresholds"):
        parts.append(_plural(inspected["python_thresholds"], "threshold"))
    return ", ".join(parts) if parts else "nothing"


def _coverage(config: AgentConfig) -> tuple[dict[str, int], list[str], str | None]:
    """Return (inspected counts, notices, skip reason) for a parsed config."""
    inspected: dict[str, int] = {}
    if config.tools:
        inspected["tools"] = len(config.tools)
        inspected["tools_described"] = sum(1 for t in config.tools if t.description.strip() and not is_localization_reference(t.description))
        inspected["tools_with_schema"] = sum(
            1 for t in config.tools if t.has_schema or t.parameters or t.has_output_schema
        )
    if config.copilot_agent:
        inspected["agent_description"] = 1
    elif not config.rule_always_applies and (config.skill is not None or config.rule_description is not None):
        inspected["skill_description"] = 1
    if config.system_prompt.strip():
        key = "instructions" if config.kind == "instructions" else "system_prompt"
        inspected[key] = 1
        if config.prompt_paths:
            inspected["nested_prompts"] = len(config.prompt_paths)
        if key == "instructions":
            inspected["lines"] = config.system_prompt.count("\n") + 1
    messages = sum(1 for m in config.messages if isinstance(m, dict))
    if messages:
        inspected["messages"] = messages
    if config.schemas:
        inspected["schemas"] = len(config.schemas)

    notes = [f"Localized description not inspected (unresolved message key): {path}" for path in config.uninspected_text]
    # Only when no tool was read: beside real tools, a stray {name, description}
    # object (an MCP resource, a chat participant) is not an unread tool.
    if config.unclaimed and not config.tools:
        shown = ", ".join(config.unclaimed[:3]) + (", ..." if len(config.unclaimed) > 3 else "")
        notes.append(
            f"{_plural(len(config.unclaimed), 'named, described object')} not inspected as tools "
            f"(no parameter schema, and not under a 'tools' key): {shown}"
        )
    if config.dropped:
        shown = ", ".join(config.dropped[:3]) + (", ..." if len(config.dropped) > 3 else "")
        notes.append(f"{_plural(len(config.dropped), 'entry')} in a tool container could not be read as a tool: {shown}")

    skipped = None
    if not inspected:
        if config.not_agent_content:
            skipped = f"this is {config.not_agent_content}, not agent-facing content"
        elif config.mcp_servers_empty:
            skipped = "this is a valid MCP server configuration, and its server list is empty"
        elif config.mcp_server_config:
            skipped = "this is a valid MCP server configuration, and it contains no tool descriptions"
        elif config.mcp_server_problem:
            skipped = _server_note(config.mcp_server_problem)
        elif config.kind == "dify":
            skipped = "no nonempty system or completion prompt was found in a Dify LLM node"
        elif config.kind in ("instructions", "prompt"):
            skipped = "the file is empty"
        else:
            skipped = "no tool definitions, system prompt, messages or output schema were recognised"
    return inspected, notes, skipped


def _server_note(problem: str) -> str:
    return f"Claude Code cannot use this MCP server configuration as written: {problem}"


NOTHING_INSPECTED_HINT = (
    "LintLang reads a tool when it has a string 'name' plus a parameter schema (inputSchema, "
    "input_schema, parameters), or sits under a 'tools' / 'functions' key. Pass "
    "--allow-uninspected to report this file as SKIPPED instead of failing."
)


def input_error_result(path: str | Path, message: str, *, unparseable: bool = False) -> ScanResult:
    """Build a result for an input that could not be loaded or parsed."""
    source = str(path)
    herm = score_text("", source_path=source)
    result = ScanResult(file=source, score=herm.score, herm=herm, input_error=message)
    result.unparseable = unparseable
    return result


def _build_scoring_text(config: AgentConfig) -> str:
    """Assemble text corpus for HERM scoring from parsed AgentConfig."""
    parts: list[str] = []
    if config.system_prompt:
        parts.append(config.system_prompt)
    for tool in config.tools:
        if tool.description and not is_localization_reference(tool.description):
            parts.append(tool.description)
    for msg in config.messages:
        content = msg.get("content", "")
        if isinstance(content, str) and content:
            parts.append(content)
    return "\n\n".join(parts)


# ── Description segment screening ──────────────────────────────────
# A tool description, a parameter description, and a skill's front-matter
# description are instructions a model acts on: the host reads them when
# deciding whether and how to call, and a poisoned one is an instruction
# channel exactly like a system prompt. The content detectors therefore
# read each description as its own prompt segment — the per-segment
# reading the WP5 calibration measured over 5,947 real descriptions
# (WP5-CALIBRATION.md). Three scoping decisions from that calibration
# are part of the design, not tuning:
# - H6 does not run over segments (C1): its checks judge whole-prompt
#   format contracts, and a description owes no output-format contract.
# - H5's whole-prompt sub-checks are scoped off segments inside
#   detect_h5 via AgentConfig.segment_role (C2, C3).
# - H7 is not run: it judges message sequences, and a segment has none.
# H4's dangling-reference sub-check stays document-scoped as well: it
# only runs on instruction documents, and a segment config is not one.

_DESCRIPTION_CONTENT_PATTERNS = ("H2", "H4", "H5")


# Keys whose values are instance data, not subschemas: text under a
# ``default``, an ``examples`` payload, or an ``enum`` member is a value
# the parameter carries, not a description of the parameter, so generic
# descent stops at these keys instead of screening data as prose.
_INSTANCE_DATA_KEYS = frozenset({"const", "default", "enum", "example", "examples"})
_NAMED_SCHEMA_MAP_KEYS = frozenset({"$defs", "definitions", "patternProperties", "dependentSchemas"})


def _parameter_description_segments(
    schema: object, display_prefix: str, source_base: str
) -> Iterator[tuple[str, str, str]]:
    """Yield (display path, source path, text) per description in a schema.

    Generic descent, not a keyword list: every mapping and sequence
    node of the parameters tree is visited, and every string
    ``description`` found is yielded — the schema's own (at the top
    call this is the root parameters object itself, which is screened
    like any other parameter description) plus descriptions under any
    schema-bearing key, named or not: ``properties``, ``items`` in both
    forms, composition subschemas, ``additionalProperties`` as a
    schema, ``$defs`` / ``definitions`` entries, and shapes no keyword
    list has named yet. ``$ref`` targets are not chased: a referenced
    definition is screened where it lives in the tree, and a ``$ref``
    node's own sibling ``description`` is screened at the reference
    site. The walk is guarded against cyclic structures (recursive
    YAML aliases, self-referential dicts) by the set of containers on
    the current path; a container shared by two branches is visited at
    both, as before.

    Display paths follow the established spelling — a property name is
    a bare step, an ``items`` schema is a ``[]`` step, tuple elements
    and other sequence members are ``[i]`` steps, every other key is a
    dotted step. The source path is the node's path inside the source
    document (rooted at the tool's schema path), for source-map region
    lookup; the source map spells mapping steps dotted and sequence
    steps ``[i]``, the same convention.
    """
    yield from _walk_schema_descriptions(schema, display_prefix, source_base, set())


def _walk_schema_descriptions(
    node: object, display: str, source: str, active: set[int]
) -> Iterator[tuple[str, str, str]]:
    if isinstance(node, dict):
        if id(node) in active:
            return
        active.add(id(node))
        try:
            text = node.get("description")
            if isinstance(text, str) and text.strip() and not is_localization_reference(text):
                yield display, f"{source}.description" if source else "", text
            for key, value in node.items():
                # A definition or property may itself be named `description`.
                # Skip prose strings, but still descend into a schema object at
                # that key (for example `$defs.description.description`).
                if (key == "description" and not isinstance(value, (dict, list))) or key in _INSTANCE_DATA_KEYS:
                    continue
                if key == "properties" and isinstance(value, dict):
                    for name, sub in value.items():
                        child_display = f"{display}.{name}" if display else f"{name}"
                        child_source = f"{source}.properties.{name}" if source else ""
                        yield from _walk_schema_descriptions(sub, child_display, child_source, active)
                elif key in _NAMED_SCHEMA_MAP_KEYS and isinstance(value, dict):
                    for name, sub in value.items():
                        child_display = f"{display}.{key}.{name}" if display else f"{key}.{name}"
                        child_source = f"{source}.{key}.{name}" if source else ""
                        yield from _walk_schema_descriptions(sub, child_display, child_source, active)
                elif key == "items" and isinstance(value, dict):
                    child_source = f"{source}.items" if source else ""
                    yield from _walk_schema_descriptions(value, f"{display}[]", child_source, active)
                elif key == "items" and isinstance(value, list):
                    for index, element in enumerate(value):
                        child_source = f"{source}.items[{index}]" if source else ""
                        yield from _walk_schema_descriptions(
                            element, f"{display}[][{index}]", child_source, active
                        )
                elif isinstance(value, (dict, list)):
                    child_display = f"{display}.{key}" if display else f"{key}"
                    child_source = f"{source}.{key}" if source else ""
                    yield from _walk_schema_descriptions(value, child_display, child_source, active)
        finally:
            active.discard(id(node))
    elif isinstance(node, list):
        if id(node) in active:
            return
        active.add(id(node))
        try:
            for index, element in enumerate(node):
                child_source = f"{source}[{index}]" if source else ""
                yield from _walk_schema_descriptions(element, f"{display}[{index}]", child_source, active)
        finally:
            active.discard(id(node))


def _description_segments(config: AgentConfig) -> list[tuple[str, str, str, SourceRegion | None]]:
    """Collect (role, text, location, region) for each description segment.

    Regions come from parser evidence: tool descriptions carry the
    region the parser computed for them, parameter descriptions resolve
    through the source map, and a skill description is its front-matter
    line. Localization references are not model-facing prose (the parser
    already reports them as uninspected) and empty descriptions carry
    no content to screen.
    """
    segments: list[tuple[str, str, str, SourceRegion | None]] = []
    selection = None if config.rule_always_applies else config.skill or config.rule_description
    if selection is not None:
        text = selection.description
        if text.strip() and not is_localization_reference(text):
            line = selection.description_line
            region = SourceRegion(line, line) if line >= 1 else None
            location = "agent.description" if config.copilot_agent else "skill.description"
            segments.append(("skill", text, location, region))
    for tool in config.tools:
        if tool.description.strip() and not is_localization_reference(tool.description):
            segments.append(("tool", tool.description, f"tool:{tool.name}.description", tool.description_region))
        for display, source_path, text in _parameter_description_segments(tool.parameters, "", tool.schema_path):
            region = config.source_map.scalar_region(source_path, text) if config.source_map and source_path else None
            if display:
                location = f"tool:{tool.name}.parameters.{display}.description"
            else:
                # The root parameters object's own description.
                location = f"tool:{tool.name}.parameters.description"
            segments.append(("parameter", text, location, region))
        for display, source_path, text in _parameter_description_segments(
            tool.output_schema, "", tool.output_schema_path
        ):
            region = config.source_map.scalar_region(source_path, text) if config.source_map and source_path else None
            suffix = f".{display}" if display else ""
            segments.append(("parameter", text, f"tool:{tool.name}.outputSchema{suffix}", region))
    return segments


def _description_segment_findings(config: AgentConfig, pattern_ids: list[str]) -> list[Finding]:
    """Screen each description segment with the content detectors.

    Each segment is screened as the standalone prompt the calibration
    measured, then its findings are re-homed: the location names the
    description, the source region is the description's own span, and
    the segment-local offset is dropped (offsets are defined against
    the owning config's system prompt, which the segment is not part
    of).
    """
    selected = [pid for pid in _DESCRIPTION_CONTENT_PATTERNS if pid in pattern_ids]
    if not selected:
        return []
    findings: list[Finding] = []
    for role, text, location, region in _description_segments(config):
        segment = AgentConfig(system_prompt=text, kind="config", source_file=config.source_file)
        segment.segment_role = role
        for pid in selected:
            for finding in PATTERNS[pid]["detect"](segment):
                finding.location = location
                finding.source_region = region
                finding.offset = None
                findings.append(finding)
    return findings


def _dify_prompt_findings(config: AgentConfig, pattern_ids: list[str]) -> list[Finding]:
    """Evaluate each Dify prompt separately and keep its YAML path and region."""
    findings: list[Finding] = []
    detectors = [PATTERNS[pid]["detect"] for pid in pattern_ids if pid in PATTERNS]
    for begin, end, path in config.prompt_segments:
        text = config.system_prompt[begin:end]
        prompt = AgentConfig(system_prompt=text, source_file=config.source_file)
        for detector in detectors:
            for finding in detector(prompt):
                finding.location = path
                if config.source_map:
                    finding.source_region = config.source_map.scalar_region(path, text, finding.offset)
                if finding.offset is not None:
                    finding.offset += begin
                findings.append(finding)
    return findings


def scan_config(
    config: AgentConfig,
    patterns: list[str] | None = None,
) -> ScanResult:
    """Score a config with HERM v1.1 + run structural detectors.

    Args:
        config: Normalized agent configuration.
        patterns: Optional list of structural pattern IDs (H1-H7).

    Returns:
        ScanResult with HERM score and structural findings.
    """
    # HERM scoring on assembled text
    text = _build_scoring_text(config)
    herm = score_text(text, source_path=config.source_file)

    # Structural detectors (H1-H7) as supplementary findings
    pattern_ids = patterns or list(PATTERNS.keys())
    if config.kind == "dify":
        structural = _dify_prompt_findings(config, pattern_ids)
    else:
        structural = []
        for pid in pattern_ids:
            if pid not in PATTERNS:
                continue
            detector = PATTERNS[pid]["detect"]
            structural.extend(detector(config))
        # Description segments are screened with the content detectors the
        # user selected, under the calibration constraints documented above.
        structural.extend(_description_segment_findings(config, pattern_ids))

    severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    structural.sort(key=lambda f: severity_order.get(f.severity.value, 5))

    _locate_config_findings(config, structural)

    inspected, notes, skipped = _coverage(config)
    result = ScanResult(
        file=config.source_file,
        score=herm.score,
        herm=herm,
        structural_findings=structural,
        inspected=inspected,
        notes=notes,
        skipped=skipped,
    )
    if config.mcp_server_problem and config.mcp_servers_declared:
        # Other content in the file, or other files, must not hide this. The
        # file was read, so it is a note and never fails a scan.
        result.server_note = _server_note(config.mcp_server_problem)
        result.notes.append(result.server_note)
    return result


def _locate_config_findings(config: AgentConfig, findings: list[Finding]) -> None:
    """Attach only positions supported by parsed nodes or text offsets."""
    for finding in findings:
        if finding.source_region is not None:
            continue
        if config.kind in ("instructions", "prompt") and finding.offset is not None:
            line = config.prompt_line_offset + config.system_prompt.count("\n", 0, finding.offset) + 1
            finding.source_region = SourceRegion(line, line)
            # Text evidence may be quoted as the entire physical line.
            prompt = config.system_prompt
            start = prompt.rfind("\n", 0, finding.offset) + 1
            end = prompt.find("\n", finding.offset)
            text_line = prompt[start : end if end != -1 else len(prompt)].strip()
            if text_line:
                finding.evidence = text_line if len(text_line) <= 200 else text_line[:197] + "..."
        elif finding.location == "system_prompt" and config.system_prompt:
            if config.kind in ("instructions", "prompt"):
                finding.source_region = SourceRegion(config.prompt_line_offset + 1, config.prompt_line_offset + 1)
            elif config.source_map and config.prompt_segments:
                segment = next(
                    (part for part in config.prompt_segments if finding.offset is not None
                     and part[0] <= finding.offset < part[1]),
                    config.prompt_segments[0] if finding.offset is None else None,
                )
                if segment:
                    begin, end, path = segment
                    value = config.system_prompt[begin:end]
                    local_offset = finding.offset - begin if finding.offset is not None else None
                    finding.source_region = config.source_map.scalar_region(path, value, local_offset)
        elif config.source_map and finding.location == "messages":
            finding.source_region = config.source_map.region(config.message_collection_path)
        elif config.source_map and finding.location.startswith("messages["):
            match = re.match(r"messages\[(\d+)\]$", finding.location)
            if match and int(match.group(1)) < len(config.message_paths):
                finding.source_region = config.source_map.region(config.message_paths[int(match.group(1))])


def _enforce_explicit(result: ScanResult, explicit: bool) -> ScanResult:
    """Fail loudly when a NAMED file holds tool-like content none of which was read.

    A named file with nothing agent-facing in it (a package.json handed over by a
    batch wrapper) is SKIPPED, which is visible and is never a PASS. A named file
    that does hold tool-like objects, none of which could be inspected, is the
    dangerous case — the author believes it is covered — so it is an input error.
    """
    unread = [note for note in result.notes if note != result.server_note]
    if explicit and result.skipped and unread and result.input_error is None:
        result.input_error = (
            f"Tool-like content was found but none of it could be inspected: {'; '.join(unread)}. "
            f"{NOTHING_INSPECTED_HINT}"
        )
    return result


def scan_file(
    path: str | Path,
    patterns: list[str] | None = None,
    explicit: bool = False,
    *,
    selection_path: Path | None = None,
) -> ScanResult:
    """Parse a file and produce a full scan result.

    Uses HERM v1.1 as the primary scorer with structural detectors
    (H1-H7) providing supplementary findings. Input failures are returned on
    the fatal ``input_error`` channel rather than raised or reported as clean.
    """
    path = Path(path)
    if not path.exists():
        return input_error_result(path, "File not found")
    if not path.is_file():
        return input_error_result(path, f"File scan requires a file: {path}")

    parsed = False
    try:
        if is_unsupported(os.path.abspath(path)):
            return _enforce_explicit(_skipped_result(path, "LintLang does not read TOML agent files"), explicit)
        if path.suffix.lower() == ".py":
            parsed = True  # Extraction reports its own syntax errors.
            return _enforce_explicit(scan_python_file(path, patterns=patterns), explicit)
        if selection_path is None and path.name.endswith(".md"):
            layout = Path(os.path.abspath(path))
            if is_claude_rule_path(layout) or is_copilot_agent_path(layout):
                selection_path = layout
        text = read_file_text(path)
        config = parse_source(text, path, selection_path=selection_path)
        parsed = True
        result = scan_config(config, patterns=patterns)
        return _enforce_explicit(result, explicit)
    except UnicodeDecodeError as error:
        return input_error_result(path, str(error), unparseable=True)
    except Exception as error:
        # Only broken syntax describes the file. A read failure, a value the
        # scanner rejects or a fault in a check stays an error for every file.
        broken = not parsed and isinstance(error, (yaml.YAMLError, json.JSONDecodeError))
        return input_error_result(path, f"Failed to parse: {error}", unparseable=broken)


def scan_source(
    text: str, path: str | Path, patterns: list[str] | None = None, explicit: bool = False
) -> ScanResult:
    """Scan in-memory source text as if it had been read from ``path``.

    ``path`` is never opened: it selects the parser (or Python extraction) and
    supplies the source identity used by locations, JSON/SARIF output, and
    baseline matching. A document handed to LintLang over standard input under
    a virtual path therefore produces the same result as the identical file on
    disk.
    """
    path = Path(path)
    try:
        if is_unsupported(os.path.abspath(path)):
            return _enforce_explicit(_skipped_result(path, "LintLang does not read TOML agent files"), explicit)
        if path.suffix.lower() == ".py":
            return _enforce_explicit(scan_python_source(text, path, patterns=patterns), explicit)
        config = parse_source(text, path)
        result = scan_config(config, patterns=patterns)
        return _enforce_explicit(result, explicit)
    except Exception as error:
        return input_error_result(path, f"Failed to parse: {error}")


def _is_test_code(filepath: Path, base_dir: Path) -> bool:
    try:
        parts = filepath.relative_to(base_dir).parts
    except ValueError:
        parts = filepath.parts
    name = filepath.stem + filepath.suffix.lower()
    return (
        any(part in ("tests", "test", "testing", "integration_tests", "__tests__") for part in parts[:-1])
        or name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"
    )


_DEFAULT_EXTENSIONS = (".yaml", ".yml", ".json", ".txt", ".md", ".mdc", ".prompt", ".py")


@_reference_batch()
def scan_directory(
    directory: str | Path,
    patterns: list[str] | None = None,
    extensions: tuple[str, ...] = _DEFAULT_EXTENSIONS,
    exclude: list[str] | None = None,
    *,
    left_out: list[Path] | None = None,
    pruned: list[Path] | None = None,
) -> dict[str, ScanResult]:
    """Scan all matching files in a directory.

    Args:
        directory: Path to scan recursively.
        patterns: Optional list of structural pattern IDs (H1-H7).
        extensions: File extensions to include, compared case-insensitively.
            By default, agent files with other names, such as .cursorrules,
            are included too.
        exclude: Glob patterns to exclude (e.g., ["CHANGELOG.md", "docs/**"]).
        left_out: Pass a list to receive the documentation files that were
            left out for their names.
        pruned: Pass a list to receive the build output, dependency and cache
            folders that were not opened.

    Automatically skips:
        - Build output, dependencies and caches, outside the folders an agent reads
        - Project documentation (README, CHANGELOG, LICENSE, etc.), unless an
          agent loads the file, such as a command named security-review.md
        - Python test code, returned as an explicit SKIPPED result
        - Files that cannot be parsed and that evidence shows are not for an
          agent (see ``_unrelated``), returned as an explicit SKIPPED result
        - .lintlangignore patterns (gitignore-style, from directory root)
        - Files matching --exclude patterns

    Returns:
        Dict mapping file paths to ScanResults.
    """
    directory = Path(directory)
    if not directory.exists():
        message = f"Directory not found: {directory}"
        return {str(directory): input_error_result(directory, message)}
    if not directory.is_dir():
        message = f"Directory scan requires a directory: {directory}"
        return {str(directory): input_error_result(directory, message)}

    results: dict[str, ScanResult] = {}

    # .lintlangignore plus --exclude, compiled once and shared with --discover
    try:
        is_filtered = build_input_filter(directory, exclude)
    except (OSError, UnicodeError) as error:
        return {str(directory): input_error_result(directory, f"Failed to read .lintlangignore: {error}")}

    extension_set = {suffix.lower() for suffix in extensions}
    # A caller's own filter decides alone.
    include_listed = extensions is _DEFAULT_EXTENSIONS
    candidates: list[Path] = []
    traversal_errors: list[OSError] = []

    def record_traversal_error(error: OSError) -> None:
        traversal_errors.append(error)

    for root, dirnames, filenames in os.walk(directory, followlinks=False, onerror=record_traversal_error):
        # Prune dependency/cache trees before traversal. File-level rejection
        # alone would still enumerate every file in a local virtualenv.
        if pruned is not None:
            pruned.extend(
                folder for folder in map(Path(root).joinpath, dirnames)
                if _is_pruned_directory(folder) and not is_filtered.excludes_directory(folder)
            )
        dirnames[:] = sorted(
            name
            for name in dirnames
            if not _is_pruned_directory(Path(root) / name)
            and not is_filtered.excludes_directory(Path(root) / name)
            and _walk_symlink(Path(root) / name, record_traversal_error) is False
        )
        for filename in sorted(filenames):
            filepath = Path(root) / filename
            if (
                (filepath.suffix.lower() in extension_set or (include_listed and is_listed(os.path.abspath(filepath))))
                and not is_filtered(filepath)
                and _walk_symlink(filepath, record_traversal_error) is False
            ):
                candidates.append(filepath)

    imported = cache(lambda: imported_files(candidates, ROOT_FILES, in_code=True))
    for filepath in sorted(candidates, key=str):
        if _is_non_prompt_file(filepath) and not _is_loaded_by_an_agent(filepath):
            if left_out is not None:
                left_out.append(filepath)
            continue
        # Test code holds fixtures ("tool1", no description), not what an agent
        # is given. Keep the exclusion visible: a directory result that silently
        # omits the file would overstate coverage. Name it explicitly to scan it.
        if filepath.suffix.lower() == ".py" and _is_test_code(filepath, directory):
            results[str(filepath)] = _skipped_result(
                filepath, "Python test code is excluded from directory scans; name this file explicitly to inspect it",
            )
            continue

        try:
            if filepath.suffix.lower() == ".py":
                result = scan_python_file(filepath, patterns=patterns)
            else:
                result = _scan_walked_file(filepath, patterns)
        except Exception as e:
            # A fault in a check says nothing about the file.
            result = input_error_result(filepath, f"Failed to parse: {e}")
        results[str(filepath)] = _skip_unrelated(result, filepath, directory, imported)

    for error in sorted(traversal_errors, key=lambda item: str(item.filename or directory)):
        failed_path = Path(error.filename) if error.filename else directory
        results[str(failed_path)] = input_error_result(failed_path, f"Failed to traverse: {error}")

    return {path: results[path] for path in sorted(results)}


def _skipped_result(filepath: Path, reason: str) -> ScanResult:
    herm = score_text("", source_path=str(filepath))
    return ScanResult(file=str(filepath), score=herm.score, herm=herm, skipped=reason)


def _is_loaded_by_an_agent(filepath: Path) -> bool:
    """A command or rule named security-review.md is not a security policy."""
    from .instructions import _should_scan_claude_agent_candidate, is_agent_file_path

    if not is_agent_file_path(filepath):
        return False
    # Claude Code ignores a README beside its subagents, but not one that
    # declares a name.
    return not is_claude_agent_path(filepath) or _should_scan_claude_agent_candidate(filepath)


def _skip_unrelated(
    result: ScanResult, filepath: Path, directory: Path, imported: Callable[[], Container[Path]],
) -> ScanResult:
    """Skip a file that cannot be parsed only if a fact about it allows that."""
    if result.input_error is None or not result.unparseable:
        return result
    from .instructions import is_agent_file_path

    if is_agent_file_path(filepath):
        return result
    from ._unrelated import evidence

    try:
        reason = evidence(filepath, directory, imported)
    except Exception:
        # The file is broken in a way that this check does not expect. Its error stays.
        reason = ""
    if not reason:
        return result
    result.skipped = f"it could not be parsed, but {reason} ({result.input_error}). Name it explicitly to require it"
    result.input_error = None
    return result


def _scan_walked_file(filepath: Path, patterns: list[str] | None) -> ScanResult:
    """Scan a file the walk met. A loose .txt is a prompt only if it reads like one."""
    if filepath.suffix.lower() == ".txt":
        from .extractors import PROMPT_SIGNALS

        try:
            text = read_file_text(filepath)
        except (OSError, UnicodeError):
            return scan_file(filepath, patterns=patterns)
        if not any(pattern.search(text) for pattern, _ in PROMPT_SIGNALS):
            return _skipped_result(
                filepath, "no prompt language was recognised in this text file (name it explicitly to scan it anyway)",
            )
    return scan_file(filepath, patterns=patterns)


def compute_health_score(findings: list[Finding]) -> float:
    """Legacy penalty-based scorer. Kept for backward compatibility.

    For new code, use scan_file().score (HERM v1.1) instead.
    """
    if not findings:
        return 100.0
    total_penalty = sum(f.severity.score for f in findings)
    capped = min(total_penalty, 100)
    return max(0.0, 100.0 - capped)


# ── Python/Pipeline scanning (metatool extension) ─────────────────────


def scan_python_file(
    path: str | Path,
    patterns: list[str] | None = None,
) -> ScanResult:
    """Scan a Python file for embedded prompts, thresholds, and pipeline issues.

    This is lintlang's metatool mode: instead of treating the whole file as a
    prompt (which gives meaningless results), it:
    1. Uses AST to extract embedded prompts from string literals
    2. Runs H1-H7 on each extracted prompt
    3. Runs P1-P2 pipeline detectors on thresholds and embedded scaffolds
    4. Scores the concatenated prompts with HERM

    Args:
        path: Path to the Python file to scan.
        patterns: Optional list of structural pattern IDs (H1-H7) to run.

    Returns a single ScanResult aggregating all findings.
    """
    from .extractors import extract_from_python_file

    path = Path(path)
    return _scan_python_extraction(extract_from_python_file(path), path, patterns=patterns)


def scan_python_source(
    text: str,
    path: str | Path,
    patterns: list[str] | None = None,
) -> ScanResult:
    """Run Python extraction over in-memory source attributed to ``path``."""
    from .extractors import extract_from_python

    path = Path(path)
    return _scan_python_extraction(extract_from_python(text, source_file=str(path)), path, patterns=patterns)


def _scan_python_extraction(
    extraction,
    path: Path,
    patterns: list[str] | None = None,
) -> ScanResult:
    """Shared Python-extraction scoring for file and in-memory sources."""
    from .extractors import (
        detect_scaffold_in_code,
        detect_uncalibrated_thresholds,
        extracted_prompts_to_configs,
    )

    # Pipeline-specific detectors (P1, P2)
    all_findings: list[Finding] = []
    all_findings.extend(detect_uncalibrated_thresholds(extraction))
    all_findings.extend(detect_scaffold_in_code(extraction))

    # Run H1-H7 on each extracted prompt
    configs = extracted_prompts_to_configs(extraction)
    prompt_texts: list[str] = []
    pattern_ids = patterns or list(PATTERNS.keys())

    for config in configs:
        prompt_texts.append(config.system_prompt)
        for pid in pattern_ids:
            if pid not in PATTERNS:
                continue
            # Only run prompt-relevant detectors (H2, H4, H5, H6 — not H1/H3/H7)
            if pid in PYTHON_EXTRACTION_EXCLUDED_PATTERNS:
                continue
            detector = PATTERNS[pid]["detect"]
            findings = detector(config)
            # Prefix location with the extraction source
            for f in findings:
                if config.source_file and not f.location.startswith(config.source_file):
                    f.location = f"{config.source_file} > {f.location}"
                f.source_region = config.source_region
            all_findings.extend(findings)

    # Tool definitions written as literals: H1/H3 apply to them as to any tool.
    if extraction.tools:
        from .patterns import ToolDef

        tool_config = AgentConfig(source_file=str(path), kind="python")
        for literal in extraction.tools:
            tool = ToolDef(
                name=literal.name, description=literal.description, parameters=literal.parameters,
                group=literal.group, has_schema=literal.has_schema,
            )
            # A display location cannot identify an occurrence. Names may
            # repeat or themselves contain dots and pair separators.
            tool.source_region = SourceRegion(literal.line, literal.line)
            tool_config.tools.append(tool)

        if "H1" in pattern_ids:
            all_findings.extend(PATTERNS["H1"]["detect"](tool_config))
        if "H3" in pattern_ids:
            # H3 is local to a schema. Python has a line for the literal,
            # but no key-level source map like the JSON and YAML parsers.
            for tool in tool_config.tools:
                config = AgentConfig(tools=[tool], source_file=str(path), kind="python")
                for finding in PATTERNS["H3"]["detect"](config):
                    finding.source_region = tool.source_region
                    all_findings.append(finding)

    # HERM scoring on concatenated extracted prompts
    combined_text = "\n\n".join(prompt_texts) if prompt_texts else ""
    herm = score_text(combined_text, source_path=str(path))

    # Sort by severity
    severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    all_findings.sort(key=lambda f: severity_order.get(f.severity.value, 5))

    inspected: dict[str, int] = {}
    if extraction.prompts:
        inspected["python_prompts"] = len(extraction.prompts)
    if extraction.thresholds:
        inspected["python_thresholds"] = len(extraction.thresholds)
    if extraction.tools:
        inspected["tools"] = len(extraction.tools)
        inspected["tools_described"] = sum(1 for t in extraction.tools if t.description.strip())
        inspected["tools_with_schema"] = sum(1 for t in extraction.tools if t.has_schema)

    notes = [
        f"Tool schema not inspected (non-literal or non-object Python expression): {t.name} at line {t.line}"
        for t in extraction.tools
        if not t.has_schema
    ]

    result = ScanResult(
        file=str(path),
        score=herm.score,
        herm=herm,
        structural_findings=all_findings,
        inspected=inspected,
        notes=notes,
        skipped=(
            None
            if inspected or extraction.parse_errors
            else "no embedded prompt literals or threshold assignments were found in this Python file"
        ),
        input_error=(
            "; ".join(f"Python parse error: {err}" for err in extraction.parse_errors)
            if extraction.parse_errors
            else None
        ),
    )
    result.unparseable = bool(extraction.parse_errors) and not inspected
    return result
