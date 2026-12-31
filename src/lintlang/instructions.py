"""One conservative definition of a repository agent-instruction input.

LintLang integrations (CI recipes, the GitHub initializer, pre-commit, editor
hosts) previously each reimplemented "which repository files are agent
instructions". This module owns that single definition so every surface can
agree without copying filename lists.

What is recognized
------------------
Only exact, documented instruction surfaces:

* root-or-nested basenames: ``AGENTS.md``, ``AGENTS.override.md``,
  ``CLAUDE.md``, ``GEMINI.md``, ``SKILL.md``, ``agent.yaml``, ``agent.yml``, ``agent.json``,
  ``.mcp.json``, ``mcp.json``, ``.windsurfrules``
* the two-segment layout ``.github/copilot-instructions.md``
* ``*.instructions.md`` files directly or indirectly under a
  ``.github/instructions`` directory — the spelling the vendor documents for
  that layout, not every Markdown file that happens to live there
* ``*.md`` files directly or indirectly under ``.kiro/steering``, ``.claude/rules``,
  or ``.github/agents``
* the other local instructions, rules, prompts, commands, output styles and
  subagents listed in ``_agent_paths.INSTRUCTION_TEXT``
* ``*.mdc`` files anywhere in the tree — the Cursor rule extension.
  Cursor's documented project layout keeps them under ``.cursor/rules``,
  but rule collections keep the same files under other roots (the largest
  public collection keeps its rules under ``rules/``), and the extension
  is the documented spelling of a Cursor rule wherever the file is kept;
  ordinary Markdown is not an instruction surface, a ``.mdc`` file is
  one wherever it lives

Case policy
-----------
Basenames and layout segments are matched **case-sensitively, exactly as the
respective vendors document them**. ``agents.md`` and ``Claude.MD`` are *not*
recognized. Case-insensitive matching would make discovery depend on whether
the host filesystem folds case, which would break determinism between macOS
and Linux CI runs; a project that wants an unusual spelling scanned can always
pass it as an explicit input, which remains canonical.

What is deliberately *not* recognized
-------------------------------------
Arbitrary Markdown, prose documentation, prompts with other names, and any
file that merely has a supported extension. Generic directory scanning
(``scanner.scan_directory``) keeps its separate, broader extension sweep. Both
use ``_agent_paths`` to decide which files an agent host loads.

Editor and host boundaries
--------------------------
Cursor project rules are recognized by their documented ``.mdc``
extension, wherever in the tree they are kept. Other editor and host
layouts may require content inspection. Repository discovery checks Claude
Code Markdown under ``.claude/agents`` for subagent front matter. The path-only
predicate and other consumers keep their existing recognized set.
The legacy ``.windsurfrules`` filename matches exactly at any depth.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path, PurePosixPath

from ._agent_paths import (
    is_active_older_global_rules,
    is_authored_folder,
    is_configuration,
    is_instruction_text,
    is_listed,
    is_unsupported,
)
from .parsers import (
    claude_agent_front_matter,
    is_claude_agent_path,
    is_claude_rule_path,
    is_copilot_agent_directory,
    is_copilot_agent_path,
    is_instruction_text_path,
    is_selection_metadata_path,
    read_file_text,
)
from .scanner import NON_PROMPT_DIRS, _walk_symlink

__all__ = [
    "RECOGNIZED_INSTRUCTION_BASENAMES",
    "RECOGNIZED_INSTRUCTION_RELATIVE_PATHS",
    "RECOGNIZED_INSTRUCTION_DIRECTORIES",
    "RECOGNIZED_INSTRUCTION_DIRECTORY_SUFFIXES",
    "RECOGNIZED_INSTRUCTION_CURSOR_RULE_SUFFIXES",
    "discover_instruction_files",
    "is_recognized_instruction_path",
]

#: Exact file basenames that name an agent instruction surface anywhere in a
#: repository. Case-sensitive (see module docstring).
RECOGNIZED_INSTRUCTION_BASENAMES = frozenset(
    {
        "AGENTS.md",
        "AGENTS.override.md",
        "CLAUDE.md",
        "GEMINI.md",
        "SKILL.md",
        "agent.yaml",
        "agent.yml",
        "agent.json",
        ".mcp.json",
        "mcp.json",
        ".windsurfrules",
    }
)

_FOLDED_BASENAMES = frozenset(name.lower() for name in RECOGNIZED_INSTRUCTION_BASENAMES)

#: Exact multi-segment layouts, matched against the tail of a path.
RECOGNIZED_INSTRUCTION_RELATIVE_PATHS = frozenset({".github/copilot-instructions.md"})

#: Instruction directories targeted by the GitHub initializer's automatic
#: single-path selection. Discovery can match other layouts independently.
RECOGNIZED_INSTRUCTION_DIRECTORIES = frozenset({".github/instructions"})

#: Filename suffixes accepted inside :data:`RECOGNIZED_INSTRUCTION_DIRECTORIES`.
#: Matched against the whole basename, so a bare ``notes.md`` sitting in that
#: directory is not an instruction file; ``.instructions.md`` is the spelling
#: the layout documents.
RECOGNIZED_INSTRUCTION_DIRECTORY_SUFFIXES = frozenset({".instructions.md"})

_DISCOVERY_DIRECTORY_SUFFIXES = {
    **{
        tuple(directory.split("/")): RECOGNIZED_INSTRUCTION_DIRECTORY_SUFFIXES
        for directory in RECOGNIZED_INSTRUCTION_DIRECTORIES
    },
    (".kiro", "steering"): frozenset({".md"}),
}

#: Filename suffixes that name an instruction surface anywhere in the tree.
#: Cursor project rules use .mdc, under ``.cursor/rules`` in a project and
#: under other roots in rule collections; ordinary Markdown stays out of
#: discovery, and a bare ``.mdc`` with no stem is not a rule file.
RECOGNIZED_INSTRUCTION_CURSOR_RULE_SUFFIXES = frozenset({".mdc"})


def _parts(path: str | os.PathLike[str]) -> tuple[str, ...]:
    """Normalized, separator-independent path segments."""
    return PurePosixPath(Path(path).as_posix()).parts


def is_recognized_instruction_path(path: str | os.PathLike[str]) -> bool:
    """Is ``path`` a documented agent-instruction surface?

    This is a purely lexical decision: the filesystem is never consulted, so
    the same answer holds for changed-file lists, virtual stdin paths, and
    real files. See the module docstring for the exact recognized set and the
    case-sensitivity policy.

    A path that is not in normal form — one ending in a separator, or carrying
    a doubled separator — is rejected rather than normalized. ``pathlib`` would
    silently turn ``AGENTS.md/`` into ``AGENTS.md`` and ``.github//instructions``
    into ``.github/instructions``, which the pre-commit ``files:`` regex, being
    a literal string match, would not; answering the same question two
    different ways depending on the caller is worse than declining the
    malformed spelling.

    Note that this lexical answer does not prune vendored or cache directories.
    :func:`discover_instruction_files` applies ``NON_PROMPT_DIRS`` pruning on
    top of it, and the pre-commit ``files:`` regex applies none, so the three
    surfaces are deliberately ordered from broadest to narrowest.
    """
    raw = os.fspath(path)
    if raw.endswith(("/", "\\")) or "//" in raw.replace("\\", "/"):
        return False

    parts = _parts(path)
    if not parts:
        return False

    name = parts[-1]
    if name in RECOGNIZED_INSTRUCTION_BASENAMES:
        return True

    tail = "/".join(parts[-2:])
    if tail in RECOGNIZED_INSTRUCTION_RELATIVE_PATHS:
        return True

    ancestors = parts[:-1]
    for directory, suffixes in _DISCOVERY_DIRECTORY_SUFFIXES.items():
        if not any(len(name) > len(suffix) and name.endswith(suffix) for suffix in suffixes):
            continue
        width = len(directory)
        if any(ancestors[index : index + width] == directory for index in range(len(ancestors) - width + 1)):
            return True

    if is_instruction_text(raw):
        return True
    return is_claude_rule_path(Path(path)) or is_copilot_agent_path(Path(path)) or any(
        len(name) > len(suffix) and name.endswith(suffix)
        for suffix in RECOGNIZED_INSTRUCTION_CURSOR_RULE_SUFFIXES
    )


def is_agent_file_path(path: str | os.PathLike[str]) -> bool:
    """Would a failure to parse ``path`` mean that an agent file is broken?

    Broader than the path-only predicate: settings, hooks and every Markdown
    file in an agents directory count too. Layouts are resolved from the
    absolute path, so a scan started inside one still recognizes its files.
    """
    layout = Path(os.path.abspath(path))
    return (
        is_recognized_instruction_path(layout)
        or is_listed(layout)
        # Some hosts and filesystems fold case. An unusual spelling is still
        # more likely to be an agent file than an unrelated one.
        or layout.name.lower() in _FOLDED_BASENAMES
        or is_claude_agent_path(layout)
        or is_selection_metadata_path(str(layout))
    )


def _should_scan_claude_agent_candidate(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        return claude_agent_front_matter(read_file_text(path)) is not None
    except (OSError, ValueError, RecursionError):
        # Let the scanner report decoding errors, parser limits and broken
        # definitions through its input-error path.
        return True


def discover_instruction_files(
    root: str | os.PathLike[str],
    *,
    additional_names: frozenset[str] = frozenset(),
    skipped_symlinks: list[Path] | None = None,
    is_excluded: Callable[[Path], bool] | None = None,
    is_excluded_dir: Callable[[Path], bool] | None = None,
    onerror: Callable[[OSError], None] | None = None,
    pruned: list[Path] | None = None,
) -> list[Path]:
    """Return every recognized instruction file under ``root``, sorted.

    ``additional_names`` selects exact, case-sensitive text filenames at any
    depth for this walk only. This does not change the path-only predicate.

    Traversal reuses :data:`lintlang.scanner.NON_PROMPT_DIRS` pruning (caches,
    vendored dependencies, ``.git``, build output) and skips directory symlinks,
    nested Windows junctions and symlinked files, so discovery cannot escape the tree
    or report the same document twice — the same rule
    :func:`lintlang.scanner.scan_directory` applies to a directory scan. A
    missing or non-directory ``root`` yields an empty list; callers decide
    whether that is an error. Paths rejected by ``is_excluded`` are skipped
    before content inspection and omitted from symlink reports. Pass
    ``onerror`` to receive directory enumeration and entry metadata errors.

    Not following a symlink is a coverage gap the caller cannot see in the
    returned list. Pass ``skipped_symlinks`` to collect the recognized
    instruction files and potential Claude Code definitions skipped for that
    reason, sorted, so the caller
    can say so instead of reporting a silently smaller scan. A symlinked
    *directory* is pruned without inspection and is therefore not collected:
    deciding whether it holds instruction files would mean following it.

    Pass ``pruned`` to collect the build output, dependency and cache folders
    that were not opened.

    Folders named ``build`` or ``dist`` are kept inside the folders an agent
    reads. Within a Copilot agent directory, visible subdirectories with otherwise
    pruned names may still hold profiles. Only Copilot profiles are scanned
    within those subdirectories.
    """
    root_path = Path(root)
    # Preserve the caller's chosen root, including a Windows volume mounted
    # at a directory. Prune junctions encountered below that root.
    if root_path.is_symlink() or not root_path.is_dir():
        return []

    found: list[Path] = []
    skipped: list[Path] = []
    profile_only_dirs: set[Path] = set()
    for current, dirnames, filenames in os.walk(root_path, followlinks=False, onerror=onerror):
        folder = Path(current)
        profiles_only = folder in profile_only_dirs
        profile_only_dirs.discard(folder)
        in_copilot_agents = is_copilot_agent_directory(folder.absolute())
        selected_dirs = []
        for name in sorted(dirnames):
            child = folder / name
            if profiles_only and name.startswith("."):
                continue
            normally_pruned = name.lower() in NON_PROMPT_DIRS or name.lower().endswith(".egg-info")
            if normally_pruned and not in_copilot_agents and is_authored_folder(child):
                normally_pruned = False
            if normally_pruned and (not in_copilot_agents or name.startswith(".")):
                if pruned is not None and not (is_excluded_dir and is_excluded_dir(child)):
                    pruned.append(child)
                continue
            if (is_excluded_dir and is_excluded_dir(child)) or _walk_symlink(child, onerror) is not False:
                continue
            selected_dirs.append(name)
            if profiles_only or normally_pruned:
                # Copilot can load profiles in an authored build or dist group.
                # Other file formats still follow the repository pruning rules.
                profile_only_dirs.add(child)
        dirnames[:] = selected_dirs
        for filename in sorted(filenames):
            candidate = folder / filename
            if profiles_only and not is_copilot_agent_path(candidate.absolute()):
                continue
            recognized = (
                profiles_only or is_recognized_instruction_path(candidate)
                or (filename in additional_names and is_instruction_text_path(candidate))
            )
            if not recognized:
                layout = Path(os.path.abspath(candidate))
                recognized = (
                    is_instruction_text(layout) or is_configuration(layout) or is_unsupported(layout)
                    or is_claude_rule_path(layout) or is_copilot_agent_path(layout)
                    or is_active_older_global_rules(layout)
                )
            if not recognized and not is_claude_agent_path(candidate):
                continue
            if is_excluded is not None and is_excluded(candidate):
                continue
            symlink = _walk_symlink(candidate, onerror)
            if symlink is None:
                continue
            if symlink:
                skipped.append(candidate)
                continue
            if recognized or _should_scan_claude_agent_candidate(candidate):
                found.append(candidate)

    if skipped_symlinks is not None:
        skipped_symlinks.extend(sorted(skipped, key=str))
    return sorted(found, key=str)
