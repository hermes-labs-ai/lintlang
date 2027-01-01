"""The files a supported agent host loads from a project.

The directory scan and discovery both read this one list. A listed file that
cannot be read is an error, never a quiet skip. Each entry comes from the
host's own documentation. File names that count in every folder, such as
AGENTS.md and SKILL.md, are in ``instructions.RECOGNIZED_INSTRUCTION_BASENAMES``.
A pattern matches the end of a path at any depth.
``**/`` stands for any number of folders and ``*`` for one name.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

#: Instruction text. A valid path is enough to select the file.
INSTRUCTION_TEXT = (
    # https://code.claude.com/docs/en/claude-directory
    "CLAUDE.local.md",
    ".claude/rules/**/*.md",
    ".claude/commands/**/*.md",
    # https://cursor.com/docs/rules and /docs/subagents. ``.cursorrules``
    # and commands are Cursor's older spellings.
    ".cursorrules",
    ".cursor/rules/**/*.mdc",
    ".cursor/agents/**/*.md",
    ".cursor/commands/**/*.md",
    # https://docs.github.com/en/copilot/reference/customization-cheat-sheet
    ".github/copilot-instructions.md",
    ".github/instructions/**/*.instructions.md",
    ".github/prompts/**/*.prompt.md",
    # https://geminicli.com/docs/core/subagents and /docs/cli/system-prompt
    ".gemini/agents/**/*.md",
    # https://docs.devin.ai/desktop/devin-local/customizations. Windsurf is now
    # Devin Desktop, which reads both folders.
    ".windsurfrules",
    ".windsurf/rules/**/*.md",
    ".windsurf/workflows/**/*.md",
    ".devin/rules/**/*.md",
    ".devin/workflows/**/*.md",
    ".devin/global_rules.md",
    # https://kiro.dev/docs/steering, /docs/custom-agents and /docs/cli/chat/manage-prompts
    ".kiro/steering/**/*.md",
    ".kiro/agents/**/*.md",
    ".kiro/prompts/**/*.md",
)

#: Instruction text that loads only under a setting or when another file is
#: absent. Discovery leaves it out, because the path cannot show that it loads.
#: A directory scan reads it like any other Markdown.
CONDITIONAL = (
    # https://code.claude.com/docs/en/output-styles: one style, chosen in the settings.
    ".claude/output-styles/**/*.md",
    # https://code.claude.com/docs/en/sub-agents: only a subagent with ``memory``.
    ".claude/agent-memory/*/MEMORY.md",
    ".claude/agent-memory-local/*/MEMORY.md",
    # https://geminicli.com/docs/cli/system-prompt: only with GEMINI_SYSTEM_MD.
    ".gemini/system.md",
    # Devin prefers .devin/global_rules.md. Discovery selects this one without it.
    ".windsurf/global_rules.md",
)

#: More than the path decides here. Claude Code ignores a subagent file that has
#: no ``name``, and Copilot ignores names that start with a dot.
SUBAGENTS = (".claude/agents/**/*.md", ".github/agents/**/*.md")

#: Settings, hooks and server lists. They rarely hold instruction text.
CONFIGURATION = (
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".codex/hooks.json",
    ".cursor/hooks.json",
    ".github/hooks/*.json",
    ".github/copilot/settings.json",
    ".github/copilot/settings.local.json",
    ".gemini/settings.json",
    ".windsurf/hooks.json",
    ".devin/hooks.v1.json",
    ".devin/mcp_config.json",
    ".devin/mcp_config.local.json",
    ".kiro/agents/**/*.json",
    ".kiro/hooks/*.json",
)

#: LintLang does not read TOML. These files are reported as skipped.
UNSUPPORTED = (
    ".codex/config.toml",
    ".codex/agents/**/*.toml",
    ".gemini/commands/**/*.toml",
)

#: Host folders. Their contents apply to the project around them, and a folder
#: below their ``skills`` can have any name, including "build" or "dist".
HOST_FOLDERS = (".agents", ".claude", ".codex", ".cursor", ".devin", ".gemini", ".github", ".kiro", ".windsurf")
# Installed code and caches, never an author's folder of instructions.
_DEPENDENCY_DIRS = frozenset({
    ".git", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox", ".venv", "__pycache__", "__pypackages__",
    "egg-info", "node_modules", "site-packages",
})


def pattern_source(pattern: str) -> str:
    """Return the regular expression that matches the end of a listed path."""
    source = re.escape(pattern).replace(r"\*\*/", "(?:[^/]+/)*").replace(r"\*", "[^/]+")
    return rf"(?:^|/){source}\Z"


def _compile(patterns: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile("|".join(map(pattern_source, patterns)))


_TEXT = _compile(INSTRUCTION_TEXT)
_CONFIGURATION = _compile(CONFIGURATION)
_UNSUPPORTED = _compile(UNSUPPORTED)
_OLDER_GLOBAL_RULES = _compile((".windsurf/global_rules.md",))
_ALL = (*INSTRUCTION_TEXT, *CONDITIONAL, *SUBAGENTS, *CONFIGURATION, *UNSUPPORTED)
_LISTED = _compile(_ALL)
_LISTED_ANY_CASE = re.compile(_LISTED.pattern, re.IGNORECASE)
_AGENT_FOLDER = re.compile(
    "|".join(
        rf"(?:^|/){re.escape(folder)}(?:/|\Z)"
        for folder in sorted(
            {pattern.partition("/**/")[0] for pattern in _ALL if "/**/" in pattern}
            | {f"{host}/skills" for host in HOST_FOLDERS}
        )
    )
)


def _posix(path: str | os.PathLike[str]) -> str:
    return Path(os.path.normpath(path)).as_posix()


def is_instruction_text(path: str | os.PathLike[str]) -> bool:
    return _TEXT.search(_posix(path)) is not None


def is_configuration(path: str | os.PathLike[str]) -> bool:
    return _CONFIGURATION.search(_posix(path)) is not None


def is_unsupported(path: str | os.PathLike[str]) -> bool:
    return _UNSUPPORTED.search(_posix(path)) is not None


def is_older_global_rules(path: str | os.PathLike[str]) -> bool:
    return _OLDER_GLOBAL_RULES.search(_posix(path)) is not None


def is_active_older_global_rules(path: Path) -> bool:
    """Does Devin read this ``.windsurf/global_rules.md``?"""
    layout = Path(os.path.abspath(path))
    return is_older_global_rules(layout) and not (layout.parent.parent / ".devin/global_rules.md").exists()


def is_listed(path: str | os.PathLike[str]) -> bool:
    """Match any listed file. Some file systems fold case, so this does too."""
    return _LISTED_ANY_CASE.search(_posix(path)) is not None


def is_authored_folder(folder: Path) -> bool:
    """Can an agent load instructions from this folder despite its name?

    Both walks skip names such as "build" and "dist" because they usually hold
    output. Inside a folder an agent reads, they are ordinary group names.
    """
    name = folder.name.lower()
    if name in _DEPENDENCY_DIRS or name.endswith(".egg-info"):
        return False
    if name == "venv" and (folder / "pyvenv.cfg").exists():
        return False
    layout = Path(os.path.abspath(folder))
    if _AGENT_FOLDER.search(layout.parent.as_posix()):
        return True
    # A skill collection or a plugin keeps its skills in a top-level folder.
    return layout.parent.name == "skills" and (folder / "SKILL.md").is_file()
