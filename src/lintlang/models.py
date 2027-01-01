"""Shared scan models and normalization types used by every detector.

This module must not import from lintlang.patterns or a detector module, so
parsers, detectors, and the compatible lintlang.patterns import surface can
share the same class objects without a cycle.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .source_map import SourceMap


class Severity(Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"

    @property
    def score(self) -> int:
        return {
            Severity.CRITICAL: 10,
            Severity.HIGH: 7,
            Severity.MEDIUM: 4,
            Severity.LOW: 2,
            Severity.INFO: 0,
        }[self]


@dataclass(frozen=True)
class SourceRegion:
    """A one-based source line span supported by parser or AST evidence."""

    start_line: int
    end_line: int

    def __post_init__(self) -> None:
        if self.start_line < 1 or self.end_line < self.start_line:
            raise ValueError("source regions require positive, ordered line numbers")


@dataclass
class Finding:
    pattern_id: str
    pattern_name: str
    severity: Severity
    location: str
    description: str
    suggestion: str
    evidence: str = ""
    sub_id: str = ""
    """Stable sub-code within the pattern, e.g. "H1.6". Empty for un-subcoded findings.

    Sub-codes exist so a finding can be cited precisely ("that's an H1.6") without
    renaming the pattern IDs people already reference. The pattern ID stays the
    citable root; the sub-code narrows it.
    """
    source_region: SourceRegion | None = None
    offset: int | None = None
    """Character offset of the evidence inside ``AgentConfig.system_prompt``.
    The scanner turns it into a file line for text inputs."""

    # Not a field. An earlier wording of the same finding, which a baseline
    # recorded with it still matches.
    recorded_description = ""

    @property
    def related_locations(self) -> tuple[tuple[str, int], ...]:
        """Other input paths and one-based lines for a grouped finding."""
        return ()

    @property
    def ci_locations(self) -> tuple[tuple[str, int], ...]:
        """Additional inputs that must be validated before publishing a CI finding."""
        return self.related_locations

    @property
    def code(self) -> str:
        """The most specific stable identifier for this finding."""
        return self.sub_id or self.pattern_id


@dataclass
class SkillMeta:
    """``name`` / ``description`` front matter of a skill or sub-agent file.

    For automatic invocation, the description helps a model select the skill.
    Manual skills still need a description for people and portable tooling."""

    name: str
    description: str
    has_name: bool = True
    has_description: bool = True
    name_line: int = 0
    description_line: int = 0
    dir_name: str = ""


@dataclass
class AgentConfig:
    """Normalized representation of an agent configuration."""

    tools: list[ToolDef] = field(default_factory=list)
    system_prompt: str = ""
    messages: list[dict] = field(default_factory=list)
    schemas: list[dict] = field(default_factory=list)
    constraints: dict = field(default_factory=dict)
    raw: dict = field(default_factory=dict)
    source_file: str = ""
    source_region: SourceRegion | None = None
    kind: str = "config"
    """What the input is: "config" (parsed YAML/JSON), "prompt" (a prompt text
    file), "instructions" (a Markdown document an agent reads, such as AGENTS.md
    or a SKILL.md body) or "python" (an extracted literal). Detectors that only
    make sense for one kind consult it rather than treating everything as a chat
    system prompt."""
    unclaimed: list[str] = field(default_factory=list)
    """Paths of tool-like objects the parser saw and did not inspect."""
    uninspected_text: list[str] = field(default_factory=list)
    """Description paths whose localization keys could not be resolved offline."""
    dropped: list[str] = field(default_factory=list)
    """Members of a tool container the parser could not read."""
    not_agent_content: str = ""
    """Set when the document is a recognised non-agent format (JSON Schema, SBOM...)."""
    prompt_paths: list[str] = field(default_factory=list)
    """Paths of prompts read from nested keys of a config."""
    skill: SkillMeta | None = None
    """Front matter of a SKILL.md / agent definition, when the file has one."""
    prompt_line_offset: int = 0
    """Lines of the source file that precede ``system_prompt`` (front matter)."""
    def __post_init__(self) -> None:
        # Parser provenance is independent per instance and internal to scans.
        # Keep it outside dataclass fields so the existing public model shape
        # (including dataclass serialization) stays compatible.
        self.source_map: SourceMap | None = None
        # Normalizing Markdown removes the first line's code indentation.
        self.initial_code_indent = False
        # Front matter of a Cursor rule (.mdc) kept outside a selection
        # definition path. The file is not classified as a skill (no H1
        # metadata checks run on it), but its description is still the
        # selection text a model reads when deciding whether to apply the
        # rule, so the scanner screens it like a skill description.
        self.rule_description: SkillMeta | None = None
        self.project_cursor_rule = False
        # An agent loads this file as instructions, whatever its text looks like.
        self.loaded_as_instructions = False
        self.copilot_agent = False
        self.claude_agent = False
        self.manual_skill_invocation = False
        # This rule's body always loads. Its description is outside selection.
        self.rule_always_applies = False
        self.prompt_segments: list[tuple[int, int, str]] = []
        # A well-formed list of MCP servers. Their tools live elsewhere.
        self.mcp_server_config = False
        self.mcp_servers_empty = False
        self.mcp_servers_declared = False
        # Why Claude Code would not start a server listed in .mcp.json.
        self.mcp_server_problem = ""
        self.message_paths: list[str] = []
        self.message_collection_path: str = ""
        self.schema_paths: list[str] = []
        # Set only on the throwaway configs the scanner builds to screen one
        # description segment ("tool", "parameter", or "skill"); empty for a
        # config's own prompt. Content detectors consult it to scope
        # prompt-level sub-checks off description segments — a description is
        # not a whole prompt, and checks that judge whole-prompt shape
        # (instruction counts, priority ordering) are category errors there.
        self.segment_role: str = ""


@dataclass
class ToolDef:
    name: str
    description: str
    parameters: dict = field(default_factory=dict)
    path: str = ""
    """JSON path of the tool object inside its file."""
    group: str = "tools"
    """Path of the enclosing container. Pairwise checks compare within a group:
    two MCP servers may each legitimately expose a tool called ``search``."""
    owner: str = ""
    has_schema: bool = False
    def __post_init__(self) -> None:
        self.source_path: str = ""
        self.schema_path: str = ""
        self.output_schema_path: str = ""
        self.output_schema: dict = {}
        self.has_output_schema: bool = False
        self.source_region: SourceRegion | None = None
        self.description_region: SourceRegion | None = None


def is_localization_reference(text: str) -> bool:
    """VS Code percent-delimited message keys are not model-facing prose."""
    return bool(re.fullmatch(r"%[A-Za-z0-9_.-]+%", text.strip()))
