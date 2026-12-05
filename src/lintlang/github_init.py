"""Safe, deterministic GitHub Actions setup for LintLang."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_WORKFLOW_PATH = Path(".github/workflows/lintlang.yml")
_ADVISORY_WORKFLOW_PATH = Path(".github/workflows/lintlang-advisory.yml")

#: Deterministic first-match order for automatic scan-target selection.
#:
#: The *membership* of this tuple is the shared recognized-instruction
#: definition owned by :mod:`lintlang.instructions`; the *order* is this
#: command's own stable preference and is asserted against the primitive by
#: the test suite. An explicit ``--path`` always wins over every entry here.
DEFAULT_INPUT_ORDER = (
    Path("AGENTS.md"),
    Path("CLAUDE.md"),
    Path(".github/copilot-instructions.md"),
    Path(".github/instructions"),
    Path("GEMINI.md"),
    Path("agent.yaml"),
    Path("agent.yml"),
    Path("agent.json"),
    Path("SKILL.md"),
    Path(".mcp.json"),
    Path("mcp.json"),
)

_WORKFLOW = """name: LintLang

on:
  pull_request:
  push:
    branches: [main]

jobs:
  scan:
    runs-on: ubuntu-latest
    permissions:
      contents: read
    steps:
      - name: Check out repository
        uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false

      - name: Scan agent instructions
        uses: hermes-labs-ai/lintlang@175a9a19414aff9a1752d3b9850d6cf58d59fb32 # v0.7.0
        with:
          path: __LINTLANG_INPUT__
          fail-on: fail
          sarif-file: lintlang.sarif

      - name: Preserve SARIF
        if: always()
        uses: actions/upload-artifact@043fb46d1a93c77aae656e7c1c64a875d1fc6a0a # v7.0.1
        with:
          name: lintlang-sarif
          path: lintlang.sarif
          if-no-files-found: error

  upload-sarif:
    needs: scan
    if: always() && (github.event_name == 'push' || (github.actor != 'dependabot[bot]' && github.event.pull_request.head.repo.full_name == github.repository))
    runs-on: ubuntu-latest
    permissions:
      actions: read
      contents: read
      security-events: write
    steps:
      - name: Check out repository for SARIF fingerprinting
        uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false

      - name: Download SARIF
        uses: actions/download-artifact@3e5f45b2cfb9172054b4087a40e8e0b5a5461e7c # v8.0.1
        with:
          name: lintlang-sarif

      - name: Upload SARIF
        uses: github/codeql-action/upload-sarif@5595ccaf912efad79be6eef63a5619ff05969be3 # v4
        with:
          sarif_file: lintlang.sarif
"""

_ADVISORY_WORKFLOW = """name: LintLang advisory

on:
  pull_request:

permissions:
  contents: read

jobs:
  inspect-instructions:
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - name: Check out repository
        uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false

      - name: Scan agent instructions
        uses: hermes-labs-ai/lintlang@8c624b1cc71d99b57efc92148ac8d3e05209e45c # v0.9.0
        with:
          path: __LINTLANG_INPUT__
"""


def configure_init_parser(subparsers: argparse._SubParsersAction) -> None:
    """Register the repository initialization command."""
    parser = subparsers.add_parser(
        "init",
        help="Add a pinned LintLang integration to the current repository",
    )
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument(
        "--github",
        action="store_true",
        help="Create .github/workflows/lintlang.yml with SARIF upload by default",
    )
    parser.add_argument(
        "--advisory",
        action="store_true",
        help="Create lintlang-advisory.yml for pull requests without a finding threshold or SARIF upload",
    )
    parser.add_argument(
        "--path",
        help="Repository-relative instruction file or directory to scan",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace an existing LintLang workflow whose content differs",
    )


def _git_root(start: Path) -> Path | None:
    current = start.resolve()
    for candidate in (current, *current.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def _scan_target(root: Path, requested: str | None) -> Path:
    if requested is None:
        target = next((candidate for candidate in DEFAULT_INPUT_ORDER if (root / candidate).exists()), None)
        if target is None:
            raise ValueError(
                "No supported instruction file was found; rerun with --path <repository-relative input>"
            )
    else:
        target = Path(requested)

    resolved_root = root.resolve()
    resolved_target = (root / target).resolve()
    try:
        relative = resolved_target.relative_to(resolved_root)
    except ValueError as error:
        raise ValueError("The scan path must stay inside the current Git repository") from error
    if not resolved_target.exists():
        raise ValueError(f"The scan path does not exist: {relative.as_posix()}")
    if not (resolved_target.is_file() or resolved_target.is_dir()):
        raise ValueError(f"The scan path is not a regular file or directory: {relative.as_posix()}")
    return relative


def _workflow(scan_target: Path, template: str) -> str:
    yaml_path = json.dumps(scan_target.as_posix(), ensure_ascii=False)
    return template.replace("__LINTLANG_INPUT__", yaml_path)


def run_init(args: argparse.Namespace) -> int:
    """Create an idempotent GitHub Actions integration without silent overwrite."""
    if not args.github:
        print("Error: select an initialization target", file=sys.stderr)
        return 2

    root = _git_root(Path.cwd())
    if root is None:
        print("Error: lintlang init must run inside a Git repository", file=sys.stderr)
        return 1

    try:
        scan_target = _scan_target(root, args.path)
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    if args.advisory:
        workflow_path, template = _ADVISORY_WORKFLOW_PATH, _ADVISORY_WORKFLOW
    else:
        workflow_path, template = _WORKFLOW_PATH, _WORKFLOW
    destination = root / workflow_path
    content = _workflow(scan_target, template)
    if destination.exists():
        if not destination.is_file():
            print(f"Error: workflow destination is not a file: {workflow_path}", file=sys.stderr)
            return 1
        if destination.read_text(encoding="utf-8") == content:
            print(f"Up to date: {workflow_path} scans {scan_target.as_posix()}")
            return 0
        if not args.force:
            print(
                f"Error: {workflow_path} already exists and differs; review it or rerun with --force",
                file=sys.stderr,
            )
            return 1

    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        destination.write_text(content, encoding="utf-8")
        action = "Updated"
        next_step = "git diff"
    else:
        with destination.open("x", encoding="utf-8") as handle:
            handle.write(content)
        action = "Created"
        next_step = "git status --short"

    print(f"{action}: {workflow_path}")
    print(f"Scans: {scan_target.as_posix()}")
    print(f"Next: {next_step} -- {workflow_path}")
    return 0
