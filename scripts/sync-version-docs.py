#!/usr/bin/env python3
"""Synchronize current LintLang release references without rewriting history."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

VERSION = r"[0-9]+\.[0-9]+\.[0-9]+(?:[A-Za-z0-9.+!-]*)"
REPLACEMENTS = (
    (re.compile(rf"(LINTLANG v){VERSION}"), r"\g<1>{version}"),
    (re.compile(rf"(\blintlang\s+v?){VERSION}"), r"\g<1>{version}"),
    (re.compile(rf"(hermes-labs-ai/lintlang@v){VERSION}"), r"\g<1>{version}"),
    (re.compile(rf"(^[ \t]*rev:[ \t]*v){VERSION}", re.MULTILINE), r"\g<1>{version}"),
)

CURRENT_PIN_REPLACEMENTS = (
    (re.compile(rf"(lintlang==){VERSION}", re.IGNORECASE), r"\g<1>{version}"),
    (re.compile(rf"(PINNED_VERSION\s*=\s*[\"']){VERSION}([\"'])"), r"\g<1>{version}\g<2>"),
    (re.compile(rf"(\bLintLang\s+v?){VERSION}(?=\s+package\b)"), r"\g<1>{version}"),
    (re.compile(rf"(\bversion\s+){VERSION}(?=\s+or newer\b)"), r"\g<1>{version}"),
    # Prose pins in the managed files below: the same current version stated
    # in words next to the pin it explains. These drifted silently at the
    # 0.8.4 bump because no pattern covered them.
    (re.compile(r"(`==)([0-9]+\.[0-9]+\.[0-9]+)"), r"\g<1>{version}"),
    (re.compile(rf"(\blintlang`?\s+v?){VERSION}(?=\s+or newer\b)"), r"\g<1>{version}"),
    (re.compile(r"(differ from\s+)([0-9]+\.[0-9]+\.[0-9]+)"), r"\g<1>{version}"),
    (re.compile(rf"(\bcurrent\s+){VERSION}(?=\s+package\b)"), r"\g<1>{version}"),
)

COMMAND_PIN_REPLACEMENTS = (
    (re.compile(rf"(uvx --from lintlang==){VERSION}"), r"\g<1>{version}"),
    (re.compile(rf"(python -m pip install(?: -U)? lintlang==){VERSION}"), r"\g<1>{version}"),
    (re.compile(rf"(pipx install lintlang==){VERSION}"), r"\g<1>{version}"),
    (re.compile(rf"(pip install --no-cache-dir lintlang==){VERSION}"), r"\g<1>{version}"),
)

PORTABLE_SKILL = Path("skills/lintlang/SKILL.md")
GITLAB_COMPONENT = Path("templates/code-quality.yml")
GITLAB_EXAMPLE = Path("examples/gitlab-code-quality.yml")
# The GitLab component accepts only X.Y.Z pins, the form of every published
# release. Any other version leaves both GitLab pins on the prior stable release.
STABLE_RELEASE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
# Name-based installers can pick a bundled copy before the portable skill.
SKILL_COPIES = {
    Path(".agents/skills/lintlang/SKILL.md"),
    Path("integrations/deepseek-harness/skills/lintlang/SKILL.md"),
}

CURRENT_PIN_FILES = {
    Path("docs/baselines.md"),
    Path("integrations/claude-code/README.md"),
    Path("integrations/claude-code/hooks-handlers/post-tool-use.py"),
    Path("integrations/claude-code/skills/lintlang-audit/SKILL.md"),
    Path("integrations/copilot-cli/README.md"),
    Path("integrations/copilot-cli/skills/lintlang-audit/SKILL.md"),
    Path("integrations/herdr/README.md"),
    Path("integrations/opencode/README.md"),
    Path("integrations/opencode/lintlang.js"),
    Path("mega-linter-plugin-lintlang/README.md"),
    Path("mega-linter-plugin-lintlang/native/lintlang.megalinter-descriptor.yml"),
    Path("mega-linter-plugin-lintlang/lintlang.megalinter-descriptor.yml"),
    PORTABLE_SKILL,
    *SKILL_COPIES,
}

JSON_VERSION_FILES = {
    Path(".zenodo.json"),
    Path("codemeta.json"),
    Path("gemini-extension.json"),
    Path("integrations/claude-code/.claude-plugin/plugin.json"),
    Path("integrations/claude-code/.cursor-plugin/plugin.json"),
    Path("integrations/claude-code/plugin.json"),
}


# Only these surfaces describe the Python distribution itself. Host plugins,
# skills and default install examples follow the last stable release.
PACKAGE_FILES = {
    Path("pyproject.toml"),
    Path("src/lintlang/__init__.py"),
    Path("CITATION.cff"),
    Path(".zenodo.json"),
    Path("codemeta.json"),
}


def product_docs(root: Path) -> list[Path]:
    candidates = [root / "llms.txt", root / "llms-full.txt"]
    candidates.extend(sorted((root / "docs").rglob("*.md")))
    return [path for path in candidates if path.is_file() and path.name.lower() != "readme.md"]


def synchronized(text: str, version: str) -> str:
    for pattern, replacement in REPLACEMENTS:
        text = pattern.sub(replacement.format(version=version), text)
    return text


def synchronized_release_surface(path: Path, text: str, version: str) -> str:
    """Update a known current-version surface while preserving held pins."""
    if re.fullmatch(r"docs/rc[0-9]+\.md", path.as_posix()):
        return text  # Historical migration and rollback instructions.
    if not STABLE_RELEASE.fullmatch(version) and path not in PACKAGE_FILES:
        if path == Path(f".github/releases/v{version}.md"):
            # Do not rewrite commands for comparing or rolling back to stable.
            return re.sub(rf"\A(# LintLang v){VERSION}", rf"\g<1>{version}", text)
        return text
    if path in {Path("README.md"), Path("docs/guide.md")}:
        # The npm Pi package and prior initializer pins have their own lifecycle.
        return re.sub(
            rf"(gh skill install hermes-labs-ai/lintlang lintlang --pin v){VERSION}",
            rf"\g<1>{version}",
            text,
        )
    if path == Path("docs/integrations.md"):
        # Pi, the managed Hermes plugin and QwenPaw's published ClawHub
        # skill each select their own scanner. Keep their install steps intact.
        sections = re.split(r"(?m)(?=^## )", text)
        return "".join(
            section if section.startswith(("## Pi\n", "## Hermes Agent\n", "## QwenPaw\n"))
            else _sync_current(path, section, version)
            for section in sections
        )
    return _sync_current(path, text, version)


def _sync_current(path: Path, text: str, version: str) -> str:
    text = synchronized(text, version)
    if path in {PORTABLE_SKILL, *SKILL_COPIES, Path("llms.txt"), Path("mega-linter-plugin-lintlang/README.md")}:
        # Only the links paired with the current scanner, never historical refs.
        text = re.sub(
            rf"(hermes-labs-ai/lintlang/(?:blob/)?v){VERSION}"
            r"(?=/(?:src/lintlang/scanner\.py|integrations/opencode/README\.md|mega-linter-plugin-lintlang/native/))",
            rf"\g<1>{version}",
            text,
        )
    if path.parent == Path(".github/releases"):
        text = re.sub(
            rf"(?m)^(# LintLang v){VERSION}(\b.*)$",
            rf"\g<1>{version}\g<2>",
            text,
            count=1,
        )
    for pattern, replacement in COMMAND_PIN_REPLACEMENTS:
        text = pattern.sub(replacement.format(version=version), text)
    if path in CURRENT_PIN_FILES:
        for pattern, replacement in CURRENT_PIN_REPLACEMENTS:
            text = pattern.sub(replacement.format(version=version), text)
    if path == Path("mega-linter-plugin-lintlang/native/lintlang.megalinter-descriptor.yml"):
        text = re.sub(
            rf'(?m)^(    native_install:\n      method: runtime_provided\n      version: "){VERSION}(")$',
            rf"\g<1>{version}\g<2>",
            text,
            count=1,
        )
    if path == GITLAB_COMPONENT:
        text = re.sub(
            rf"(?m)^(    lintlang-version:\n(?:      [^\n]*\n)*?      default: '){VERSION}(')$",
            rf"\g<1>{version}\g<2>",
            text,
            count=1,
        )
    if path in JSON_VERSION_FILES:
        text = re.sub(
            rf'(?m)^(\s*"version"\s*:\s*"){VERSION}("\s*,?)$',
            rf"\g<1>{version}\g<2>",
            text,
            count=1,
        )
    if path == Path("codemeta.json"):
        text = re.sub(
            rf"(pypi\.org/project/lintlang/){VERSION}(/?)",
            rf"\g<1>{version}\g<2>",
            text,
        )
    if path == Path("CITATION.cff"):
        text = re.sub(rf'(?m)^(version:\s*"){VERSION}("\s*)$', rf"\g<1>{version}\g<2>", text)
    if path == Path("pyproject.toml"):
        project = re.search(r"(?ms)^\[project\]\s*$.*?(?=^\[|\Z)", text)
        if project is None:
            raise ValueError("pyproject.toml has no [project] table")
        updated = re.sub(
            rf'(?m)^(version\s*=\s*"){VERSION}("\s*)$',
            rf"\g<1>{version}\g<2>",
            project.group(0),
            count=1,
        )
        text = text[: project.start()] + updated + text[project.end() :]
    if path == Path("src/lintlang/__init__.py"):
        text = re.sub(
            rf'(?m)^(__version__\s*=\s*"){VERSION}("\s*)$',
            rf"\g<1>{version}\g<2>",
            text,
            count=1,
        )
    return text


def release_surfaces(root: Path, version: str) -> list[Path]:
    relative_paths = CURRENT_PIN_FILES | JSON_VERSION_FILES | PACKAGE_FILES | {
        GITLAB_COMPONENT,
        GITLAB_EXAMPLE,
        Path(f".github/releases/v{version}.md"),
        Path("README.md"),
        Path("docs/guide.md"),
    }
    paths = set(product_docs(root))
    paths.update(root / path for path in relative_paths if (root / path).is_file())
    return sorted(paths)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    if re.fullmatch(VERSION, args.version) is None:
        parser.error("--version must be a three-component release version")

    changed: list[Path] = []
    root = args.root.resolve()
    # While staging an RC, validate stable defaults independently. Never
    # "repair" the public install channel as a side effect of RC preparation.
    stable = None
    changelog = root / "CHANGELOG.md"
    if args.check and not STABLE_RELEASE.fullmatch(args.version) and changelog.is_file():
        release = re.search(
            r"(?m)^## \[([0-9]+\.[0-9]+\.[0-9]+)\] - \d{4}-\d{2}-\d{2}$",
            changelog.read_text(encoding="utf-8"),
        )
        if not release:
            parser.error("Cannot verify stable pins without a dated stable changelog entry")
        stable = release[1]
    for path in release_surfaces(root, args.version):
        before = path.read_text(encoding="utf-8")
        relative = path.relative_to(root)
        version = args.version
        if stable and relative not in PACKAGE_FILES and relative.parent != Path(".github/releases"):
            version = stable
        source = before
        if STABLE_RELEASE.fullmatch(version) and relative in SKILL_COPIES and (root / PORTABLE_SKILL).is_file():
            source = (root / PORTABLE_SKILL).read_text(encoding="utf-8")
        after = synchronized_release_surface(relative, source, version)
        if after == before:
            continue
        changed.append(path)
        if not args.check:
            path.write_text(after, encoding="utf-8")

    for path in changed:
        print(path.relative_to(root))
    return int(args.check and bool(changed))


if __name__ == "__main__":
    raise SystemExit(main())
