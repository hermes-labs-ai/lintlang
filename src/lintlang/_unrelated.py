"""Facts that let a directory scan skip a file which it cannot parse.

A directory scan reports a file that it cannot parse as an error, except the
three kinds of file below. An imported file is never one of them, and neither
is a file that shows a kagent agent, a prompt or tools.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Container
from pathlib import Path

import yaml

from .parsers import _normalize, read_file_text

SKIPPED_KINDS = "a lockfile, a test fixture or a set of Kubernetes-style manifests"
_LOCKFILES = frozenset({
    "conda-lock.yml", "npm-shrinkwrap.json", "package-lock.json", "packages.lock.json", "pnpm-lock.yaml",
})
# The first key of pnpm-lock.yaml and conda-lock.yml.
_LOCKFILE_TEXT = re.compile(r"(?:[ \t]*(?:#[^\n]*)?\n|---[ \t]*\n)*(?:lockfileVersion|version|metadata)[ \t]*:")
_TEST_FOLDERS = frozenset({"__tests__", "spec", "test", "tests"})
_FIXTURE_FOLDERS = frozenset({"fixtures", "testdata"})
_MAX_REPEATS = 100
# A kagent agent, found in the text because the file cannot be parsed. Its
# prompt can be short or kept in a ConfigMap. https://kagent.dev/docs
_KAGENT_GROUP = re.compile(r"""\bapiVersion["']?\s*:\s*["']?(?:[\w-]+\.)*kagent\.dev/""")
_AGENT_KIND = re.compile(r"""\bkind["']?\s*:\s*["']?\w*Agent(?:Template)?\b""")


def evidence(path: Path, root: Path, imported: Callable[[], Container[Path]]) -> str:
    """Say why ``path`` may be skipped, or return an empty string.

    ``imported`` returns the files that an instruction file loads by name.
    """
    named = _named_reason(path, root)
    suffix = path.suffix.lower()
    is_yaml = suffix in (".yaml", ".yml")
    if not named and not is_yaml:
        return ""
    try:
        text = read_file_text(path) if is_yaml or suffix == ".json" else ""
    except (OSError, UnicodeError):
        text = ""
    if _KAGENT_GROUP.search(text) and _AGENT_KIND.search(text):
        return ""
    # A real lockfile can be large and holds nothing for an agent.
    lockfile = path.name in _LOCKFILES and _LOCKFILE_TEXT.match(text) is not None and "apiVersion" not in text
    skip_content = not is_yaml or lockfile
    documents, complete = ([], False) if skip_content else _documents(text)
    if any(map(_is_read_by_agents, documents)):
        return ""
    if not named and not (complete and len(documents) > 1 and all(map(_is_manifest, documents))):
        return ""
    if path.resolve() in imported():
        return ""
    return named or "each YAML document in it is a Kubernetes-style manifest with apiVersion and kind"


def _named_reason(path: Path, root: Path) -> str:
    if path.name in _LOCKFILES:
        return "it is a lockfile"
    folders = path.relative_to(root).parts[:-1]
    tests = next((index for index, part in enumerate(folders) if part in _TEST_FOLDERS), len(folders))
    return "it is a fixture in a test folder" if _FIXTURE_FOLDERS.intersection(folders[tests:]) else ""


def _documents(text: str) -> tuple[list[object], bool]:
    """Return the YAML documents before the first error, and whether that is all of them."""
    documents: list[object] = []
    try:
        # BaseLoader reads every value as text, so no unusual value stops it.
        for document in yaml.load_all(text, Loader=yaml.BaseLoader):  # noqa: S506 - builds only text
            documents.append(document)
    except (yaml.YAMLError, ValueError, OverflowError, RecursionError):
        return documents, False
    return documents, True


def _is_manifest(document: object) -> bool:
    return isinstance(document, dict) and {"apiVersion", "kind"} <= document.keys()


def _is_read_by_agents(document: object) -> bool:
    """Whether a document holds a prompt or tools that LintLang reads."""
    if not isinstance(document, (dict, list)):
        return False
    try:
        document = _without_repeats(document)
        config = _normalize(document, "") if isinstance(document, dict) else _normalize({}, "", document=document)
    except (TypeError, ValueError, RecursionError):
        return True  # It has tools or prompts of a wrong shape, or cannot be searched.
    return bool(config.system_prompt or config.tools) or any(
        isinstance(message, dict) and "role" in message for message in config.messages
    )


def _without_repeats(document: object) -> object:
    """Copy a document, or raise ValueError when it has too many aliases.

    A few lines of nested aliases can stand for millions of values.
    """
    seen: set[int] = set()
    repeats = 0

    def copy(node: object) -> object:
        nonlocal repeats
        if not isinstance(node, (dict, list)):
            return node
        if id(node) in seen:
            repeats += 1
            if repeats > _MAX_REPEATS:
                raise ValueError("too many aliases to inspect the document")
        seen.add(id(node))
        return {key: copy(value) for key, value in node.items()} if isinstance(node, dict) else [*map(copy, node)]

    return copy(document)
