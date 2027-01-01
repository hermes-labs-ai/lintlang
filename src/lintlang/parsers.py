"""Input parsers for agent configs.

Supports:
- YAML (tool definitions, agent configs)
- JSON (OpenAI-style, Anthropic-style)
- Plain text (system prompts)

All parsers normalize to AgentConfig.
"""

from __future__ import annotations

import json
import math
import os
import re
from collections.abc import Hashable, Iterator
from datetime import date, datetime
from pathlib import Path

import yaml

from ._agent_paths import is_instruction_text, is_older_global_rules
from .ingestion import DESCRIPTION_KEYS, discover_tools
from .patterns import AgentConfig, SkillMeta, ToolDef, is_localization_reference
from .source_map import SourceMap


class UnicodeDecodeErrorWithHint(UnicodeDecodeError, ValueError):
    """UnicodeDecodeError carrying an actionable remediation message."""

    def __init__(self, message: str, original: UnicodeDecodeError):
        super().__init__(
            original.encoding,
            original.object,
            original.start,
            original.end,
            original.reason,
        )
        self.message = message

    def __str__(self) -> str:
        return self.message


_WIDE_ENCODING_SAMPLE_BYTES = 8192
_WIDE_ENCODING_MIN_NUL_RATIO = 0.20


def _looks_like_bomless_wide_encoding(raw: bytes) -> bool:
    """Return whether valid UTF-8 bytes have a UTF-16/32 NUL signature.

    ASCII-heavy UTF-16 and UTF-32 without a BOM are also valid UTF-8 because
    their zero high bytes decode as U+0000. Inspecting a bounded prefix is
    sufficient: a genuinely wide-encoded document has the pattern from its
    first code unit, while an isolated NUL in otherwise valid UTF-8 content is
    not an encoding signal.
    """
    sample = raw[:_WIDE_ENCODING_SAMPLE_BYTES]
    if not sample:
        return False

    # ASCII-heavy UTF-16 and UTF-32 are at least 50% and 75% NUL bytes,
    # respectively. Twenty percent leaves room for mixed text while keeping a
    # sparse accidental U+0000 well below the encoding threshold.
    return sample.count(0) / len(sample) >= _WIDE_ENCODING_MIN_NUL_RATIO


def decode_file_bytes(raw: bytes) -> str:
    """Decode raw bytes as UTF-8 with actionable decode errors.

    ASCII-heavy UTF-16/UTF-32 without a byte-order mark decodes as valid UTF-8.
    Detect its repeated NUL-byte density without rejecting isolated U+0000 bytes
    in otherwise valid UTF-8 text.
    """
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            message = (
                "LintLang reads UTF-8 and the file appears to be UTF-16 encoded. "
                "Please save or convert the file as UTF-8."
            )
        else:
            message = "File is not valid UTF-8. LintLang requires UTF-8 encoding."
        raise UnicodeDecodeErrorWithHint(message, error) from error
    if _looks_like_bomless_wide_encoding(raw):
        nul_offset = raw.index(0)
        raise UnicodeDecodeErrorWithHint(
            "LintLang reads UTF-8 and the file appears to be UTF-16 or UTF-32 "
            "without a byte-order mark. Please save or convert the file as UTF-8.",
            UnicodeDecodeError(
                "utf-8", raw, nul_offset, nul_offset + 1, "wide-encoding NUL-byte pattern"
            ),
        )
    return decoded


def read_file_text(path: str | Path) -> str:
    """Read UTF-8 text with the universal newlines used by ``Path.read_text``."""
    path = Path(path)
    return decode_file_bytes(path.read_bytes()).replace("\r\n", "\n").replace("\r", "\n")


def parse_file(path: str | Path) -> AgentConfig:
    """Parse a file into an AgentConfig based on extension."""
    path = Path(path)
    return parse_source(read_file_text(path), path)


def is_instruction_text_path(path: Path) -> bool:
    """Paths that select the text parser independently of repository layout."""
    suffix = path.suffix.lower()
    return suffix in _MARKDOWN_SUFFIXES or suffix in (".txt", ".prompt") or path.name in _RULE_BASENAMES


def parse_source(text: str, path: str | Path, *, selection_path: Path | None = None) -> AgentConfig:
    """Parse in-memory source text as if it had been read from ``path``.

    ``path`` is used only for suffix dispatch and source identity; it is never
    opened, so a virtual path (for example a document arriving on standard
    input) selects the same parser and reports the same locations as the real
    file would. An optional selection path supplies project layout context
    for Markdown front matter without changing the source identity.
    """
    path = Path(path)

    suffix = path.suffix.lower()
    if suffix in (".yaml", ".yml"):
        return parse_yaml(text, source_file=str(path))
    elif suffix == ".json":
        return parse_json(text, source_file=str(path))
    elif (
        is_instruction_text_path(path)
        or (path.name == ".md" and is_claude_rule_path(selection_path or path))
    ):
        return parse_text(text, source_file=str(path), selection_path=selection_path)
    else:
        # Try JSON, then YAML, then plain text
        try:
            return parse_json(text, source_file=str(path))
        except UnpairedSurrogateError:
            # The document was recognized as JSON. Do not silently reclassify
            # its invalid text as a prompt when the suffix is unknown.
            raise
        except (json.JSONDecodeError, ValueError):
            pass
        try:
            return parse_yaml(text, source_file=str(path))
        except yaml.YAMLError:
            pass
        return parse_text(text, source_file=str(path), selection_path=selection_path)


_MAX_YAML_BASE60_INTEGER_LENGTH = 256


class YamlIntegerLimitError(ValueError):
    """The YAML document contains a base-60 integer above the parser limit."""


class UnpairedSurrogateError(ValueError):
    """A structured input contains a Unicode escape without its matching half."""


_SURROGATE = re.compile(r"[\ud800-\udfff]")
_SURROGATE_ERROR = "Invalid text: unpaired Unicode surrogate in structured input."


class _BoundedSafeLoader(yaml.SafeLoader):
    _syntax_changed = False

    def flatten_mapping(self, node: yaml.MappingNode) -> None:
        # Keep the first and last positions of each inherited pair. That
        # preserves dict insertion order and the winning values while bounding
        # the number of flattened entries when merge sources share aliases.
        merged: dict[int, tuple[yaml.Node, yaml.Node]] = {}
        positions: dict[int, tuple[int, int]] = {}
        for position, pair in enumerate(self._inherited_yaml_pairs(node)):
            identity = id(pair)
            first, last = positions.get(identity, (position, position))
            if last != first:
                del merged[last]
            merged[position] = pair
            positions[identity] = (first, position)

        if merged:
            node.value = [*merged.values(), *node.value]

    def _inherited_yaml_pairs(self, node: yaml.MappingNode) -> Iterator[tuple[yaml.Node, yaml.Node]]:
        index = 0
        while index < len(node.value):
            key, value = node.value[index]
            if key.tag != "tag:yaml.org,2002:merge":
                if key.tag == "tag:yaml.org,2002:value":
                    self._syntax_changed = True
                    key.tag = "tag:yaml.org,2002:str"
                index += 1
                continue

            self._syntax_changed = True
            del node.value[index]
            if isinstance(value, yaml.MappingNode):
                self.flatten_mapping(value)
                yield from value.value
            elif isinstance(value, yaml.SequenceNode):
                sources = []
                for member in value.value:
                    if not isinstance(member, yaml.MappingNode):
                        raise yaml.constructor.ConstructorError(
                            "while constructing a mapping", node.start_mark,
                            f"expected a mapping for merging, but found {member.id}", member.start_mark,
                        )
                    self.flatten_mapping(member)
                    sources.append(member.value)
                # The first merge source wins. SafeLoader's mapping construction
                # applies later pairs last, with local keys after inherited keys.
                for pairs in reversed(sources):
                    yield from pairs
            else:
                raise yaml.constructor.ConstructorError(
                    "while constructing a mapping", node.start_mark,
                    f"expected a mapping or list of mappings for merging, but found {value.id}", value.start_mark,
                )

    def compose_scalar_node(self, anchor: str | None) -> yaml.ScalarNode:
        node = super().compose_scalar_node(anchor)
        # PyYAML leaves escaped UTF-16 pairs as separate code points. Normalize
        # at composition so the source map and parsed keys and values agree.
        if _SURROGATE.search(node.value):
            node.value = node.value.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "surrogatepass")
        return node

    def construct_scalar(self, node: yaml.Node) -> str:
        # Composition also runs on tentative YAML and optional JSON location
        # metadata. Enforce text validity only when constructing actual values.
        value = super().construct_scalar(node)
        if _SURROGATE.search(value):
            raise UnpairedSurrogateError(_SURROGATE_ERROR)
        return value

    def construct_yaml_int(self, node: yaml.Node) -> int:
        value = self.construct_scalar(node)
        # The upstream base-60 constructor uses increasingly large powers of 60.
        # Bound that work before construction, leaving other integer formats alone.
        if len(value) > _MAX_YAML_BASE60_INTEGER_LENGTH and ":" in value:
            raise YamlIntegerLimitError(
                f"YAML base-60 integer exceeds the {_MAX_YAML_BASE60_INTEGER_LENGTH}-character limit."
            )
        return super().construct_yaml_int(node)


_BoundedSafeLoader.add_constructor("tag:yaml.org,2002:int", _BoundedSafeLoader.construct_yaml_int)


class _ClaudeAgentLoader(_BoundedSafeLoader):
    """Read plain values as Claude Code does, by the YAML 1.2 core schema.

    PyYAML follows YAML 1.1, where ``on`` and ``yes`` are booleans and
    ``2026-01-01`` is a date. Claude Code 2.1.358 reads all of them as text.
    """

    yaml_implicit_resolvers: dict[str, list[tuple[str, re.Pattern[str]]]] = {}

    def construct_core_int(self, node: yaml.Node) -> int:
        value = self.construct_scalar(node)
        base = {"0o": 8, "0x": 16}.get(value[:2], 10)
        return int(value if base == 10 else value[2:], base)


for _tag, _pattern, _first in (
    ("null", r"(?:~|null|Null|NULL|)", ["~", "n", "N", ""]),
    ("bool", r"(?:true|True|TRUE|false|False|FALSE)", list("tTfF")),
    ("int", r"(?:[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+)", list("-+0123456789")),
    ("float", r"(?:[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))",
     list("-+0123456789.")),
):
    _ClaudeAgentLoader.add_implicit_resolver(f"tag:yaml.org,2002:{_tag}", re.compile(rf"{_pattern}\Z"), _first)
_ClaudeAgentLoader.add_constructor("tag:yaml.org,2002:int", _ClaudeAgentLoader.construct_core_int)


class _UniqueKeyFrontMatterLoader(_BoundedSafeLoader):
    """Check each authored metadata mapping before merging inherited defaults."""

    document_label: str

    def __init__(self, stream: str):
        super().__init__(stream)
        self._key_marks: dict[yaml.MappingNode, list[yaml.Mark]] = {}
        self._checked_mappings: set[yaml.MappingNode] = set()

    def compose_node(self, parent: yaml.Node | None, index: yaml.Node | int | None) -> yaml.Node:
        if isinstance(parent, yaml.MappingNode) and index is None:
            # An alias node carries its definition's mark, so retain each key occurrence.
            self._key_marks.setdefault(parent, []).append(self.peek_event().start_mark)
        return super().compose_node(parent, index)

    def flatten_mapping(self, node: yaml.MappingNode) -> None:
        # Merges can revisit an alias whose inherited keys have already been flattened.
        if node not in self._checked_mappings:
            self._checked_mappings.add(node)
            seen: set[Hashable] = set()
            merge_key = object()
            for (key_node, _), mark in zip(node.value, self._key_marks.get(node, ()), strict=True):
                if key_node.tag == "tag:yaml.org,2002:merge":
                    key = merge_key
                elif key_node.tag == "tag:yaml.org,2002:value":
                    key = key_node.value
                else:
                    key = self.construct_object(key_node)
                if not isinstance(key, Hashable):
                    continue  # SafeLoader reports invalid mapping keys.
                if key in seen:
                    raise ValueError(
                        f"Duplicate YAML key in {self.document_label} front matter "
                        f"at line {mark.line + 2}, column {mark.column + 1}"
                    )
                seen.add(key)
        super().flatten_mapping(node)


class _SkillFrontMatterLoader(_UniqueKeyFrontMatterLoader):
    document_label = "SKILL.md"


_COPILOT_INTEGER = re.compile(r"[+-]?(?:0|[1-9][0-9]*|0x[0-9a-fA-F]+|0o[0-7]+|0b[01]+)")
_COPILOT_FLOAT = re.compile(
    r"[+-]?(?:(?:[0-9]+\.[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?|[0-9]+[eE][+-]?[0-9]+)"
)


def _finite_copilot_integer(value: str) -> bool:
    if value.lstrip("+-").startswith(("0b", "0o", "0x")):
        try:
            return math.isfinite(int(value, 0))
        except OverflowError:
            return False
    return math.isfinite(float(value))


class _CopilotAgentFrontMatterLoader(_UniqueKeyFrontMatterLoader):
    document_label = "the Copilot agent profile"

    def resolve(self, kind, value, implicit):
        tag = super().resolve(kind, value, implicit)
        if kind is not yaml.ScalarNode or not implicit[0]:
            return tag
        # Keep the CLI's scalar typing and literal merge keys local to profiles.
        if tag == "tag:yaml.org,2002:bool" and value.lower() in {"true", "false"}:
            return tag
        if _COPILOT_INTEGER.fullmatch(value):
            return "tag:yaml.org,2002:int" if _finite_copilot_integer(value) else "tag:yaml.org,2002:str"
        if _COPILOT_FLOAT.fullmatch(value):
            return "tag:yaml.org,2002:float" if math.isfinite(float(value)) else "tag:yaml.org,2002:str"
        if tag == "tag:yaml.org,2002:float" and value.lower().lstrip("+-") in {".inf", ".nan"}:
            return "tag:yaml.org,2002:null"
        if tag in {
            "tag:yaml.org,2002:bool",
            "tag:yaml.org,2002:int",
            "tag:yaml.org,2002:float",
            "tag:yaml.org,2002:merge",
            "tag:yaml.org,2002:timestamp",
        }:
            return "tag:yaml.org,2002:str"
        return tag


class _TolerantLoader(_BoundedSafeLoader):
    """SafeLoader that reads application tags (`!!python/name:...`, `!Ref`, `!ENV`)
    as plain data instead of failing. Nothing is constructed or executed."""


def _construct_unknown(loader: yaml.SafeLoader, tag_suffix: str, node: yaml.Node) -> object:
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    return loader.construct_mapping(node, deep=True)


_TolerantLoader.add_multi_constructor("!", _construct_unknown)
_TolerantLoader.add_multi_constructor("tag:yaml.org,2002:python/", _construct_unknown)

_JSONC_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|//[^\r\n]*|/\*.*?\*/|\S', re.DOTALL)


def _mask_jsonc(text: str) -> str:
    """Replace comments and trailing commas with spaces, never changing strings."""
    masked = list(text)
    previous = ""
    pending_comma = None
    for token in _JSONC_TOKEN.finditer(text):
        value = token.group()
        if value.startswith(("//", "/*")):
            # Keep newlines and token boundaries (1/*...*/2 is not 12).
            masked[token.start():token.end()] = re.sub(r"[^\r\n]", " ", value)
            continue
        if pending_comma is not None and value in ("}", "]"):
            masked[pending_comma] = " "
        # Do not turn an empty element such as [,] into an empty list.
        pending_comma = token.start() if value == "," and previous not in ("", "[", "{", ":", ",") else None
        previous = value
    return "".join(masked)


def _validate_json_unicode(data: object) -> None:
    """json.loads pairs valid UTF-16 escapes but also accepts isolated halves."""
    pending = [data]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            pending.extend(value)
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
        elif isinstance(value, str) and _SURROGATE.search(value):
            raise UnpairedSurrogateError(_SURROGATE_ERROR)


def _source_map(text: str, data: object) -> SourceMap | None:
    try:
        root = yaml.compose(text, Loader=_TolerantLoader)
    except yaml.YAMLError:
        return None
    return SourceMap(text, root, data) if root is not None else None


class _LocatedLoader(_TolerantLoader):
    def get_single_data(self) -> tuple[object, yaml.Node | None]:
        """Follow SafeLoader's single-document path, retaining the syntax tree."""
        root = self.get_single_node()
        data = self.construct_document(root) if root is not None else None
        # Source-map precedence and traversal limits depend on the original
        # merge nodes. Recompose only when flattening changed the tree.
        return data, None if self._syntax_changed else root


def parse_yaml(text: str, source_file: str = "") -> AgentConfig:
    """Parse YAML agent config."""
    data, root = yaml.load(text, Loader=_LocatedLoader)  # noqa: S506 - SafeLoader subclass
    if not isinstance(data, (dict, list)):
        return AgentConfig(system_prompt=text, source_file=source_file, raw={}, kind="prompt")
    locations = _source_map(text, data) if root is None else SourceMap(text, root, data)
    if isinstance(data, list):
        return _normalize({}, source_file, document=data, source_map=locations)
    dify_prompts = _dify_prompts(data)
    if dify_prompts is not None:
        config = AgentConfig(raw=data, source_file=source_file, kind="dify")
        config.source_map = locations
        config.prompt_paths = [path for path, _ in dify_prompts]
        _set_prompt_parts(config, dify_prompts)
        return config
    return _normalize(data, source_file, source_map=locations)


_MCP_BASENAMES = frozenset({".mcp.json", "mcp.json"})


def parse_json(text: str, source_file: str = "") -> AgentConfig:
    """Parse a JSON agent config with an optional leading UTF-8 signature."""
    text = text.removeprefix("\ufeff")
    marked_text = text
    extensions: list[str] = []

    def constant(name: str) -> float:
        extensions.append(name)
        return float(name.replace("Infinity", "inf"))

    try:
        data = json.loads(text, parse_constant=constant)
    except json.JSONDecodeError as strict_error:
        extensions.append("comments or trailing commas")
        # JSON with comments / trailing commas (.vscode/*.json, tsconfig.json).
        try:
            marked_text = _mask_jsonc(text)
            data = json.loads(marked_text, parse_constant=constant)
        except json.JSONDecodeError:
            raise strict_error from None
    _validate_json_unicode(data)
    if isinstance(data, list):
        return _normalize({}, source_file, document=data, source_map=_source_map(marked_text, data))
    if not isinstance(data, dict):
        raise ValueError("JSON root must be an object or an array")
    config = _normalize(data, source_file, source_map=_source_map(marked_text, data))
    if extensions and config.mcp_servers_declared:
        # Claude Code 2.1.358 loads no servers from .mcp.json unless it is
        # strict JSON. VS Code's mcp.json does allow comments.
        config.mcp_server_config = config.mcp_servers_empty = False
        config.mcp_server_problem = f"it is not strict JSON, because it holds {extensions[0]}"
    return config


# A leading thematic break is valid in a body-only skill. Require a
# recognizable first field before treating an unmatched fence as a header.
_SKILL_HEADER_START = re.compile(
    r"\A(?:\ufeff)?---[ \t]*\r?\n(?:[ \t]*(?:#[^\r\n]*)?\r?\n)*"
    r"""[ \t]*(?P<quote>['"]?)(?:name|description|license|compatibility|metadata|allowed-tools|"""
    r"disable-model-invocation|version)(?P=quote)[ \t]*:(?=[ \t\r\n]|\Z)"
)
_EMPTY_SKILL_HEADER = re.compile(r"\A(?:\ufeff)?---[ \t]*\r?\n---[ \t]*(?:\r?\n|\Z)")
_FRONT_MATTER = re.compile(r"\A(?:\ufeff)?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_PROJECT_MARKDOWN_FRONT_MATTER = re.compile(
    r"\A(?:\ufeff)?---[ \t]*\r?\n(.*?)^---[ \t]*(?:\r?\n|\Z)", re.DOTALL | re.MULTILINE
)
_MARKDOWN_SUFFIXES = frozenset({".md", ".markdown", ".mdc"})
_RULE_BASENAMES = frozenset({".cursorrules", ".windsurfrules"})
_INSTRUCTION_BASENAMES = frozenset({"AGENTS.md", "AGENTS.override.md", "CLAUDE.md", "GEMINI.md", "SKILL.md"})
_CHAT_PROMPT_HEADING = re.compile(r"(?im)^\s{0,3}#{1,6}\s*(?:(?:system|developer|assistant)\s+)?prompt\b")
_CHAT_ROLE_OPENING = re.compile(
    r"\A(?:\s{0,3}#{1,6}[^\n]*\n+)?\s*(?:you are|act as|your role is)\b",
    re.IGNORECASE,
)


def _is_documented_instruction_path(source_file: str) -> bool:
    """Return whether a Markdown path names a documented instruction surface."""
    path = Path(source_file)
    if path.name in _INSTRUCTION_BASENAMES:
        return True
    parts = path.parts
    if parts[-2:] == (".github", "copilot-instructions.md"):
        return True
    return path.name.endswith(".instructions.md") and any(
        parts[index : index + 2] == (".github", "instructions") for index in range(len(parts) - 1)
    )


def is_claude_rule_path(path: Path) -> bool:
    """Recognize the Markdown layout Claude Code loads as project rules."""
    parents = Path(os.path.normpath(path)).parts[:-1]
    return path.name.endswith(".md") and any(
        parents[index : index + 2] == (".claude", "rules") for index in range(len(parents) - 1)
    )


def is_copilot_agent_directory(path: Path) -> bool:
    """Recognize visible directories in a GitHub Copilot project-agent tree."""
    parts = Path(os.path.normpath(path)).parts
    return any(
        parts[index : index + 2] == (".github", "agents")
        and not any(part.startswith(".") for part in parts[index + 2 :])
        for index in range(len(parts) - 1)
    )


def is_copilot_agent_path(path: Path) -> bool:
    """Recognize project agent profiles used by GitHub Copilot."""
    return (
        path.suffix == ".md"
        and not path.name.startswith(".")
        and is_copilot_agent_directory(path.parent)
    )


def is_selection_metadata_path(source_file: str) -> bool:
    """Recognize selection definition paths.

    - ``SKILL.md`` in any directory.
    - ``.claude/agents/<name>.md``: direct children only, not subdirectories.
    - ``.claude/commands/**/*.md``: at any depth.
    """
    path = Path(source_file)
    if path.name == "SKILL.md":
        return True
    if path.suffix.lower() not in _MARKDOWN_SUFFIXES:
        return False
    parts = path.parts
    if path.suffix.lower() == ".md" and parts[-3:-1] == (".claude", "agents"):
        return True
    # Claude Code names every .md under .claude/commands/, at any depth, as a
    # namespaced command (commands/frontend/component.md -> /frontend:component);
    # its docs list no carve-out for asset folders, so commands/review/assets/x.md
    # is /review:assets:x. https://code.claude.com/docs/en/slash-commands
    return path.suffix.lower() == ".md" and any(
        parts[index:index + 2] == (".claude", "commands") for index in range(len(parts) - 2)
    )


def _is_cursor_rule_path(source_file: str) -> bool:
    """A Cursor rule file by extension, wherever it sits in the tree.

    Mirrors the recognition in ``instructions.py``: ``*.mdc`` anywhere is
    a rule surface (a bare ``.mdc`` with no stem is not a rule file).
    Discovery reads every such file, so its front-matter ``description``
    is selection text a model acts on even when the file is kept outside
    ``.cursor/rules`` — in a rule collection's ``rules/`` root, say.
    """
    path = Path(source_file)
    return path.suffix.lower() == ".mdc" and path.stem != ""


def _markdown_is_chat_prompt(body: str) -> bool:
    """Recognize explicit chat-prompt evidence without relying on a filename."""
    return bool(_CHAT_PROMPT_HEADING.search(body) or _CHAT_ROLE_OPENING.search(body))


_CLAUDE_AGENT_NAME_LINE = re.compile(r"^name[ \t]*:", re.MULTILINE)
_CLAUDE_AGENT_OPEN_HEADER = re.compile(r"\A(?:\ufeff)?---[ \t]*\r?\n((?:[^\r\n]*\S[^\r\n]*(?:\r?\n|\Z))+)")
_SIMPLE_YAML_ENTRY = re.compile(r"^([A-Za-z_-]+):[ \t]+(.+?)[ \t]*$")
_YAML_SPECIAL_TEXT = re.compile(r"[{}\[\]*&#!|>%@`]|: ")


def is_claude_agent_path(path: Path) -> bool:
    """Recognize Markdown at any depth in a Claude Code agents directory."""
    parents = Path(os.path.abspath(path)).parts[:-1]
    return path.name.endswith(".md") and any(
        parts == (".claude", "agents") for parts in zip(parents, parents[1:], strict=False)
    )


def _quote_simple_yaml_values(text: str) -> str:
    """Quote one-line values the way Claude Code does when strict parsing fails.

    A description such as ``Use when: reviewing`` is not valid YAML, but Claude
    Code loads it. Treating it as broken would report a working subagent.
    """
    lines = []
    for line in text.splitlines():
        entry = _SIMPLE_YAML_ENTRY.match(line)
        if entry:
            key, value = entry.groups()
            quoted = len(value) > 1 and value[0] == value[-1] and value[0] in "\"'"
            if not quoted and _YAML_SPECIAL_TEXT.search(value):
                line = f"{key}: {json.dumps(value, ensure_ascii=False)}"
        lines.append(line)
    return "\n".join(lines)


def load_front_matter(text: str) -> dict | None:
    """Read a rule's front matter mapping, accepting an unquoted glob."""
    match = _FRONT_MATTER.match(text)
    if match is None:
        return None
    try:
        meta = yaml.load(match.group(1), Loader=_BoundedSafeLoader)  # noqa: S506 - SafeLoader subclass
    except yaml.YAMLError:
        meta = yaml.load(  # noqa: S506 - SafeLoader subclass
            _quote_simple_yaml_values(match.group(1)), Loader=_BoundedSafeLoader
        )
    return meta if isinstance(meta, dict) else None


def claude_agent_front_matter(text: str) -> tuple[dict, str] | None:
    """Return the fields and YAML of a Claude Code subagent definition.

    None means documentation kept beside the definitions, which has no ``name``.
    A file that declares a name but that Claude Code would not load for its
    front matter raises ValueError.
    """
    subject = "the Claude Code subagent"
    match = _FRONT_MATTER.match(text)
    if match is None:
        header = _CLAUDE_AGENT_OPEN_HEADER.match(text)
        if header and _CLAUDE_AGENT_NAME_LINE.search(header.group(1)):
            raise ValueError(f"Unclosed YAML front matter in {subject} at line 1, column 1")
        return None
    source = match.group(1)
    try:
        meta = yaml.load(source, Loader=_ClaudeAgentLoader)  # noqa: S506 - SafeLoader subclass
    except yaml.YAMLError as error:
        try:
            source = _quote_simple_yaml_values(source)
            meta = yaml.load(source, Loader=_ClaudeAgentLoader)  # noqa: S506 - SafeLoader subclass
        except yaml.YAMLError:
            if not _CLAUDE_AGENT_NAME_LINE.search(source):
                return None
            mark = getattr(error, "problem_mark", None)
            # The opening fence is on line 1, before the parsed YAML.
            where = f" at line {mark.line + 2}, column {mark.column + 1}" if mark is not None else ""
            raise ValueError(f"Invalid YAML front matter in {subject}{where}") from None
    if not isinstance(meta, dict) or meta.get("name") in (None, ""):
        return None
    name = meta["name"]
    if not isinstance(name, str) or not name.strip():
        problem = "must be text"
    elif len(name) > 256:
        problem = "is longer than 256 characters"
    elif name.lstrip().startswith("-"):
        problem = "starts with '-'"
    elif ":" in name:
        problem = "contains ':'"
    else:
        return meta, source
    raise ValueError(f"The front matter name of {subject} {problem}, so Claude Code does not load the file")


def parse_text(text: str, source_file: str = "", *, selection_path: Path | None = None) -> AgentConfig:
    """Parse a text file an agent reads.

    Markdown instruction documents (AGENTS.md, CLAUDE.md, a SKILL.md body) are
    distinct from Markdown that explicitly presents itself as a chat prompt.
    Chat-prompt shape checks apply only when the content supplies that evidence.
    SKILL.md headers must close and contain a YAML mapping with unique keys
    in each authored mapping. A leading Markdown divider alone is allowed.

    YAML front matter carrying ``name`` / ``description`` on a selection
    definition path is the selection-time metadata of a skill or sub-agent. It is read as such and kept out of the
    body, so its keys are neither linted as prose nor silently ignored.
    """
    path = Path(source_file)
    layout = path if selection_path is None else selection_path
    claude_rule = is_claude_rule_path(layout)
    copilot_agent = is_copilot_agent_path(layout)
    # A host-specific rule or agent can also have the basename SKILL.md.
    skill_document = path.name == "SKILL.md" and not (claude_rule or copilot_agent)
    suffix = path.suffix.lower()
    body = text
    skill = None
    rule = None
    rule_always_applies = False
    manual_skill_invocation = False
    project_cursor_rule = False
    offset = 0
    claude_agent = is_claude_agent_path(layout) and not (skill_document or claude_rule or copilot_agent)
    agent_definition = claude_agent_front_matter(text) if claude_agent else None

    # The general matcher expects a line between fences. Do not let it read
    # past an empty skill header into a later Markdown section.
    if skill_document and _EMPTY_SKILL_HEADER.match(text):
        raise ValueError("SKILL.md front matter must be a YAML mapping")
    match = (_PROJECT_MARKDOWN_FRONT_MATTER if claude_rule or copilot_agent else _FRONT_MATTER).match(text)
    if skill_document and match is None and _SKILL_HEADER_START.match(text):
        raise ValueError("Unclosed YAML front matter in SKILL.md at line 1, column 1")
    if copilot_agent and match is None and re.match(r"\A(?:\ufeff)?---[ \t]*(?:\r?\n|\Z)", text):
        raise ValueError("Unclosed YAML front matter in the Copilot agent profile at line 1, column 1")
    if match and claude_rule:
        # Claude Code removes the front matter even when its paths field cannot be parsed.
        offset = text[: match.end()].count("\n")
        body = text[match.end() :]
    elif match:
        if copilot_agent:
            loader = _CopilotAgentFrontMatterLoader
        elif skill_document:
            loader = _SkillFrontMatterLoader
        else:
            loader = _BoundedSafeLoader
        front_matter = match.group(1)
        try:
            if agent_definition is not None:
                meta, front_matter = agent_definition
            else:
                meta = yaml.load(front_matter, Loader=loader)  # noqa: S506 - SafeLoader subclass
        except yaml.YAMLError as error:
            if skill_document or copilot_agent:
                subject = "the Copilot agent profile" if copilot_agent else "SKILL.md"
                message = f"Invalid YAML front matter in {subject}"
                mark = getattr(error, "problem_mark", None)
                if mark is not None:
                    # The opening fence is on line 1, before the parsed YAML.
                    message += f" at line {mark.line + 2}, column {mark.column + 1}"
                raise ValueError(message) from None
            meta = None
        if copilot_agent and meta is not None and not isinstance(meta, dict):
            raise ValueError("Copilot agent profile front matter must be a YAML mapping")
        if skill_document and not isinstance(meta, dict):
            raise ValueError("SKILL.md front matter must be a YAML mapping")
        if isinstance(meta, dict) or (copilot_agent and meta is None):
            offset = text[: match.end()].count("\n")
            body = text[match.end() :]
            cursor_rule = _is_cursor_rule_path(source_file)
            if meta is None:
                meta = {}
            if cursor_rule and meta.get("alwaysApply") is True:
                # PyYAML also coerces YAML 1.1 aliases such as "on" to true.
                # Only the documented boolean form bypasses selection checks.
                locations = _source_map(match.group(1), meta)
                value = locations.nodes.get("alwaysApply") if locations is not None else None
                rule_always_applies = isinstance(value, yaml.ScalarNode) and value.value.lower() == "true"
            selection_source = source_file if selection_path is None else str(selection_path)
            if copilot_agent:
                skill = _skill_meta(meta, match.group(1), source_file)
                locations = _source_map(match.group(1), meta)
                if "name" in meta and not isinstance(meta["name"], str):
                    name_key = locations.key_region("name") if locations is not None else None
                    location = f" at line {name_key.start_line + 1}" if name_key is not None else ""
                    raise ValueError(f"Copilot agent profile name must be text{location}")
                description_key = locations.key_region("description") if locations is not None else None
                if description_key is not None:
                    skill.description_line = description_key.start_line + 1
            elif cursor_rule:
                project_cursor_rule = Path(selection_source).parts[-3:-1] == (".cursor", "rules")
                # Rule collections outside the project layout also carry
                # selection prose, without project-rule H1 checks.
                if project_cursor_rule or "description" in meta:
                    rule = _skill_meta(meta, match.group(1), source_file)
            elif skill_document or (
                is_selection_metadata_path(selection_source) and ("description" in meta or "name" in meta)
            ):
                skill = _skill_meta(meta, front_matter, source_file)
                manual_skill_invocation = skill_document and _manual_skill(meta, match.group(1))
            elif agent_definition is not None:
                # Selection checks do not run on nested definitions. A missing
                # description is different: Claude Code does not load the file.
                skill = _skill_meta(meta, front_matter, source_file)
                if skill.description.strip():
                    skill = None

    if copilot_agent and skill is None:
        skill = _skill_meta({}, "", source_file)

    kind = "prompt"
    if path.name in _RULE_BASENAMES or claude_rule:
        kind = "instructions"
    elif suffix in _MARKDOWN_SUFFIXES:
        kind = "instructions"
        if (
            skill is None
            and not project_cursor_rule
            and not _is_documented_instruction_path(source_file)
            and _markdown_is_chat_prompt(body)
        ):
            kind = "prompt"

    leading = len(body) - len(body.lstrip())
    offset += body[:leading].count("\n")
    stripped = body.strip()
    config = AgentConfig(
        system_prompt=stripped,
        source_file=source_file,
        raw={"system_prompt": stripped},
        kind=kind,
        skill=skill,
        prompt_line_offset=offset,
    )
    if kind == "instructions" and suffix in _MARKDOWN_SUFFIXES:
        indent = body[:leading].rsplit("\n", 1)[-1]
        config.initial_code_indent = len(indent.expandtabs(4)) >= 4
    config.loaded_as_instructions = is_instruction_text(path) or is_older_global_rules(path)
    config.rule_description = rule
    config.rule_always_applies = rule_always_applies
    config.manual_skill_invocation = manual_skill_invocation
    config.project_cursor_rule = project_cursor_rule
    config.copilot_agent = copilot_agent
    config.claude_agent = claude_agent
    return config


def _manual_skill(meta: dict, raw_front_matter: str) -> bool:
    # Only a direct YAML boolean can opt out. SafeLoader also turns yes/on
    # into True and resolves aliases and merges before we see the mapping.
    field = "disable-model-invocation"
    if meta.get(field) is not True:
        return False
    root = yaml.compose(raw_front_matter, Loader=_SkillFrontMatterLoader)
    if not isinstance(root, yaml.MappingNode):
        return False
    return any(
        isinstance(key, yaml.ScalarNode)
        and key.value == field
        and isinstance(value, yaml.ScalarNode)
        and value.start_mark.index > key.end_mark.index
        and raw_front_matter[key.end_mark.index:value.start_mark.index].strip() == ":"
        and raw_front_matter[value.start_mark.index:value.end_mark.index].lower() == "true"
        for key, value in root.value
    )


def _skill_meta(meta: dict, raw_front_matter: str, source_file: str) -> SkillMeta:
    def line_of(key: str) -> int:
        for number, line in enumerate(raw_front_matter.splitlines(), start=2):
            if re.match(rf"{re.escape(key)}\s*:", line):
                return number
        return 1

    name = meta.get("name")
    description = meta.get("description")
    path = Path(source_file)
    return SkillMeta(
        name=name if isinstance(name, str) else "",
        description=description if isinstance(description, str) else "",
        has_name="name" in meta,
        has_description="description" in meta,
        name_line=line_of("name"),
        description_line=line_of("description"),
        # A bare SKILL.md still has a parent. Resolve its lexical directory
        # without following symlinks or opening a virtual stdin path.
        dir_name=Path(os.path.abspath(path)).parent.name if path.name == "SKILL.md" else "",
    )


def _set_prompt_parts(config: AgentConfig, parts: list[tuple[str, str]]) -> None:
    position = 0
    segments: list[tuple[int, int, str]] = []
    for index, (path, value) in enumerate(parts):
        if index:
            position += 2  # the two newlines inserted by normalization
        segments.append((position, position + len(value), path))
        position += len(value)
    config.system_prompt = "\n\n".join(value for _, value in parts)
    config.prompt_segments = segments


def _source_child(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key


def _dify_prompts(data: dict) -> list[tuple[str, str]] | None:
    """Recognize Dify Workflow/Chatflow exports and read authored LLM prompts."""
    app = data.get("app")
    if data.get("kind") != "app" or not isinstance(app, dict) or app.get("mode") not in ("workflow", "advanced-chat"):
        return None
    workflow = data.get("workflow")
    graph = workflow.get("graph") if isinstance(workflow, dict) else None
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    if not isinstance(nodes, list):
        raise ValueError("Dify DSL export needs a workflow.graph.nodes list.")

    prompts: list[tuple[str, str]] = []
    for index, node in enumerate(nodes):
        payload = node.get("data") if isinstance(node, dict) else None
        if not isinstance(payload, dict) or payload.get("type") != "llm":
            continue
        template = payload.get("prompt_template")
        path = f"workflow.graph.nodes[{index}].data.prompt_template"
        if isinstance(template, list):
            for message_index, message in enumerate(template):
                if isinstance(message, dict) and message.get("role") == "system":
                    _append_dify_prompt(prompts, message, f"{path}[{message_index}]")
        elif isinstance(template, dict):
            _append_dify_prompt(prompts, template, path)
        elif template is not None:
            raise ValueError(f"Dify LLM prompt template must be a list or mapping at {path}.")
    return prompts


def _append_dify_prompt(prompts: list[tuple[str, str]], template: dict, path: str) -> None:
    field = "jinja2_text" if template.get("edition_type") == "jinja2" else "text"
    value = template.get(field)
    if value is None:
        return
    if not isinstance(value, str):
        raise ValueError(f"Dify LLM prompt must be text at {path}.{field}.")
    if value.strip():
        prompts.append((f"{path}.{field}", value))


def _normalize(
    data: dict, source_file: str, document: object = None, source_map: SourceMap | None = None
) -> AgentConfig:
    """Normalize various config formats to AgentConfig.

    ``document`` is the parsed root when it is not a mapping (a root array of
    tools, messages, or prompt-bearing records); ``data`` is then empty.
    """
    config = AgentConfig(raw=data, source_file=source_file)
    config.source_map = source_map
    _read_mcp_server_config(config, data)
    root_prompt_path = ""

    # Extract system prompt
    for key in ("system_prompt", "system", "systemPrompt", "instructions", "prompt"):
        if key in data and isinstance(data[key], str):
            config.system_prompt = data[key]
            root_prompt_path = key
            # An MCP server's instructions describe its interface; they are
            # not the host agent's complete system prompt or execution budget.
            if key == "instructions" and isinstance(data.get("server"), dict) and "tools" in data:
                config.kind = "server"
            break

    # Prompts kept under nested keys (`agent.templates.system_template`,
    # `agents[].instructions`, `llm.system_prompt`) are prompts too.
    has_root_prompt = bool(config.system_prompt)
    nested = _nested_prompts(data if document is None else document)
    if nested:
        parts = [(root_prompt_path, config.system_prompt)] if config.system_prompt else []
        parts += [(path, text) for path, text in nested if text != config.system_prompt]
        _set_prompt_parts(config, parts)
        config.prompt_paths = [path for path, _ in nested]
        # Several templates joined together are not ONE chat prompt: counting
        # "instructions" or demanding one output contract across them is
        # meaningless. A top-level system prompt keeps its chat-prompt role,
        # even when the same config also contains subordinate templates.
        if not has_root_prompt:
            config.kind = "templates"
    elif config.system_prompt:
        _set_prompt_parts(config, [(root_prompt_path, config.system_prompt)])

    # Extract tools — by shape, wherever they sit (see ingestion.py)
    _validate_root_tool_names(data)
    found = discover_tools(document if document is not None else data)
    config.not_agent_content = found.veto
    config.unclaimed = found.unclaimed
    config.dropped = found.dropped
    for item in found.tools:
        source_path = "" if item.path == "<root>" else item.path
        schema_path = source_map.path_for_value(item.parameters, under=source_path) if source_map else ""
        output_schema_path = (
            source_map.path_for_value(item.output_schema, under=source_path)
            if source_map and item.has_output_schema else ""
        )
        # Missing descriptions belong to this declaration, while described
        # tools can point to the prose the detector actually inspected.
        tool_region = None
        if source_map:
            for name_path in (
                _source_child(source_path, "function.name"),
                _source_child(source_path, "custom.name"),
                _source_child(source_path, "name"),
            ):
                tool_region = source_map.scalar_region(name_path, item.name)
                if tool_region:
                    break
            if tool_region is None:
                tool_region = source_map.key_region(source_path) or source_map.region(source_path)
        description_region = None
        if source_map and item.description:
            for prefix in (
                _source_child(source_path, "function"),
                _source_child(source_path, "custom"),
                source_path,
            ):
                for key in DESCRIPTION_KEYS:
                    description_region = source_map.scalar_region(_source_child(prefix, key), item.description)
                    if description_region:
                        break
                if description_region:
                    break
        tool = ToolDef(
            name=item.name,
            description=item.description,
            parameters=item.parameters,
            path=item.path,
            group=item.group,
            owner=item.owner,
            has_schema=item.has_schema,
        )
        tool.output_schema = item.output_schema
        tool.has_output_schema = item.has_output_schema
        tool.source_path = source_path
        tool.schema_path = schema_path
        tool.output_schema_path = output_schema_path
        tool.source_region = tool_region
        tool.description_region = description_region
        config.tools.append(tool)

    for item in found.tools:
        if is_localization_reference(item.description):
            config.uninspected_text.append(f"{item.path}.description")
        config.uninspected_text.extend(_localized_descriptions(item.parameters, f"{item.path}.parameters"))
        config.uninspected_text.extend(_localized_descriptions(item.output_schema, f"{item.path}.outputSchema"))

    # Extract messages
    messages_data = _root_message_sequence(document) if document is not None else data.get("messages", [])
    if isinstance(messages_data, list):
        config.messages = messages_data
        config.message_collection_path = "" if document is not None else "messages"
        config.message_paths = [
            f"{config.message_collection_path}[{index}]" for index in range(len(messages_data))
        ]
        # Also extract system prompt from messages if not already found
        if not config.system_prompt:
            for index, msg in enumerate(messages_data):
                if isinstance(msg, dict) and msg.get("role") == "system":
                    content = msg.get("content", "")
                    if isinstance(content, str):
                        _set_prompt_parts(config, [(f"{config.message_paths[index]}.content", content)])
                    break

    # Extract schemas (structured output definitions)
    for key in ("response_format", "output_schema", "schema", "schemas"):
        if key in data:
            val = data[key]
            if isinstance(val, dict):
                config.schemas.append(val)
                config.schema_paths.append(key)
            elif isinstance(val, list):
                for index, member in enumerate(val):
                    if isinstance(member, dict):
                        config.schemas.append(member)
                        config.schema_paths.append(f"{key}[{index}]")

    # Extract constraints
    for key in ("constraints", "config", "settings", "parameters"):
        if key in data and isinstance(data[key], dict):
            config.constraints.update(data[key])

    return config


_REMOTE_MCP_TYPES = ("http", "streamable-http", "sse", "ws")


def _claude_mcp_problem(servers: dict) -> str:
    """Say why Claude Code would not start a server from ``.mcp.json``.

    These are the checks that Claude Code 2.1.358 reports with ``claude mcp
    list``. See https://code.claude.com/docs/en/mcp.
    """
    for name, server in servers.items():
        if not isinstance(server, dict):
            return f"server {name!r} is not an object"
        kind = server.get("type", "stdio")
        if "type" not in server and "url" in server and "command" not in server:
            return f'server {name!r} has a "url" but no "type"'
        if kind != "stdio" and kind not in _REMOTE_MCP_TYPES:
            return f"server {name!r} has an unknown type"
        target, mapping = ("command", "env") if kind == "stdio" else ("url", "headers")
        if not isinstance(server.get(target), str) or not server[target].strip():
            return f'server {name!r} needs a "{target}"'
        args = server.get("args", []) if kind == "stdio" else []
        if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
            return f'"args" of server {name!r} must be a list of strings'
        values = server.get(mapping, {})
        if not isinstance(values, dict) or not all(isinstance(value, str) for value in values.values()):
            return f'"{mapping}" of server {name!r} must map names to strings'
        timeout = server.get("timeout", 0)
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
            return f'"timeout" of server {name!r} must be a number'
    return ""


def _is_mcp_server(server: object) -> bool:
    """A server starts from a command or is reached at a URL."""
    if not isinstance(server, dict):
        return False
    targets = [server[key] for key in ("command", "url", "httpUrl", "serverUrl") if key in server]
    args = server.get("args", [])
    return (
        bool(targets)
        and all(isinstance(target, str) and target.strip() for target in targets)
        and isinstance(args, list)
        and all(isinstance(arg, str) for arg in args)
        and all(isinstance(server.get(key, {}), dict) for key in ("env", "headers"))
    )


def _is_codex_plugin(root: Path) -> bool:
    """Codex reads a plugin's ``.mcp.json`` by its own rules: a ``url`` needs no ``type``.

    See https://developers.openai.com/codex/plugins/build.
    """
    return (root / ".codex-plugin/plugin.json").is_file() and not (root / ".claude-plugin/plugin.json").is_file()


def _read_mcp_server_config(config: AgentConfig, data: dict) -> None:
    """Recognize a well-formed server list, such as a project's ``.mcp.json``.

    Claude Code reads ``.mcp.json``, so its rules decide there, except in a Codex plugin. ``servers`` is
    VS Code's spelling. Other files can use either key for anything.
    """
    name = Path(config.source_file).name
    if name not in _MCP_BASENAMES:
        return
    servers = data.get("servers" if name == "mcp.json" and "mcpServers" not in data else "mcpServers")
    if name == ".mcp.json" and not _is_codex_plugin(Path(config.source_file).parent):
        config.mcp_servers_declared = "mcpServers" in data
        if not isinstance(servers, dict):
            config.mcp_server_problem = 'it has no "mcpServers" object'
        else:
            config.mcp_server_problem = _claude_mcp_problem(servers)
        config.mcp_server_config = not config.mcp_server_problem
    else:
        config.mcp_server_config = isinstance(servers, dict) and all(map(_is_mcp_server, servers.values()))
    config.mcp_servers_empty = config.mcp_server_config and not servers


_MESSAGE_ROLES = frozenset({"system", "developer", "user", "assistant", "tool"})


def _root_message_sequence(document: object) -> list[dict] | None:
    """Return a root array only when every member has message-envelope shape."""
    if not isinstance(document, list) or not document:
        return None
    if not all(
        isinstance(member, dict)
        and member.get("role") in _MESSAGE_ROLES
        and (
            isinstance(member.get("content"), (str, list))
            or (member.get("role") == "assistant" and member.get("content") is None and "tool_calls" in member)
        )
        for member in document
    ):
        return None
    return document


_PROMPT_KEY = re.compile(
    r"^(?:system|system[_-]?(?:prompt|message|template|instructions?)|instructions?|"
    r"[\w-]*prompt(?:[_-]?template)?|(?:instance|task|user|developer)[_-]template|persona|preamble|backstory|goal)$",
    re.IGNORECASE,
)
_PROMPT_MIN_CHARS = 40


def _nested_prompts(data: object, path: str = "", depth: int = 0) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    if depth > 8:
        return found
    if isinstance(data, dict):
        for key, value in data.items():
            child = f"{path}.{key}" if path else str(key)
            if isinstance(value, str):
                if depth > 0 and _PROMPT_KEY.match(str(key)) and len(value.strip()) >= _PROMPT_MIN_CHARS:
                    found.append((child, value))
            elif str(key) not in ("properties", "inputSchema", "input_schema", "parameters", "messages"):
                found.extend(_nested_prompts(value, child, depth + 1))
    elif isinstance(data, list):
        for index, member in enumerate(data):
            found.extend(_nested_prompts(member, f"{path}[{index}]", depth + 1))
    return found


def _validate_root_tool_names(data: dict) -> None:
    """Reject a root tool whose ``name`` is not a string, naming its location."""
    key = "tools" if "tools" in data else "functions"
    tools_data = data.get(key, [])
    if not isinstance(tools_data, list):
        return
    for index, td in enumerate(tools_data):
        if not isinstance(td, dict) or "name" not in td or isinstance(td["name"], str):
            continue
        if td.get("type") == "function" and "function" in td:
            continue
        name = td["name"]
        yaml_type = {
            bool: "boolean",
            int: "integer",
            float: "number",
            type(None): "null",
            list: "array",
            dict: "object",
            date: "timestamp",
            datetime: "timestamp",
            bytes: "binary",
        }.get(type(name), type(name).__name__)
        raise ValueError(f"{key}[{index}].name must be a string, got {yaml_type}")


def _localized_descriptions(value: object, path: str) -> list[str]:
    """List unresolved schema-description keys without fetching sibling files."""
    paths: list[str] = []
    if isinstance(value, dict):
        for key, member in value.items():
            child = f"{path}.{key}"
            if key == "description" and isinstance(member, str) and is_localization_reference(member):
                paths.append(child)
            elif isinstance(member, (dict, list)):
                paths.extend(_localized_descriptions(member, child))
    elif isinstance(value, list):
        for index, member in enumerate(value):
            paths.extend(_localized_descriptions(member, f"{path}[{index}]"))
    return paths
