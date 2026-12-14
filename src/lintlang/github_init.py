"""Safe, deterministic GitHub Actions setup for LintLang."""

from __future__ import annotations

import argparse
import errno
import json
import os
import stat
import sys
import uuid
from pathlib import Path

_WORKFLOW_PATH = Path(".github/workflows/lintlang.yml")
_ADVISORY_WORKFLOW_PATH = Path(".github/workflows/lintlang-advisory.yml")

#: Deterministic first-match order for automatic scan-target selection.
#:
#: Keep automatic targets within the pinned Action's parser capabilities.
#: The v0.9.0 Action can misread .windsurfrules as a YAML mapping. An
#: explicit --path always takes precedence.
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
    Path("AGENTS.override.md"),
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
        uses: hermes-labs-ai/lintlang@cdc8a88c1fb212a5384728ab0a2f5e4ca74107c9 # v0.10.0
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
        uses: hermes-labs-ai/lintlang@cdc8a88c1fb212a5384728ab0a2f5e4ca74107c9 # v0.10.0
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


def _check_workflow_path(root: Path, destination: Path) -> None:
    from .scanner import _walk_symlink

    for path in (root / ".github", destination.parent, destination):
        if _walk_symlink(path, None):
            raise ValueError(f"workflow path must not be a symlink or junction: {path.relative_to(root)}")


def _write_new(path: Path, data: bytes, mode: int) -> None:
    """Create with the caller's umask and remove only our file on a failed write."""
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), mode)
    created = None
    try:
        with os.fdopen(descriptor, "wb") as stream:
            created = os.fstat(stream.fileno())
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        # Ctrl-C must also leave an exclusive-create destination retryable.
        try:
            if created is not None and os.path.samestat(created, path.lstat()):
                path.unlink()
        except FileNotFoundError:
            pass
        raise


def _install_workflow(root: Path, destination: Path, content: str, force: bool) -> str:
    """Publish only complete workflows. Never upgrade a create to an overwrite."""
    _check_workflow_path(root, destination)
    try:
        existing = destination.lstat()
    except FileNotFoundError:
        existing = None
    if existing is not None:
        relative = destination.relative_to(root)
        if not stat.S_ISREG(existing.st_mode):
            raise ValueError(f"workflow destination is not a file: {relative}")
        original = destination.read_bytes()
        if original.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n") == content:
            return "Up to date"
        if not force:
            raise ValueError(f"{relative} already exists and differs; review it or rerun with --force")
        if not existing.st_mode & 0o222 or not os.access(destination, os.W_OK):
            raise ValueError(f"workflow is not writable: {relative}")

    data = content.replace("\n", os.linesep).encode("utf-8")
    destination.parent.mkdir(parents=True, exist_ok=True)
    _check_workflow_path(root, destination)
    temporary = destination.with_name(f".lintlang-{uuid.uuid4().hex}")
    _write_new(temporary, data, 0o666 if existing is None else 0o600)
    try:
        _check_workflow_path(root, destination)
        if existing is None:
            # Windows rename and POSIX link both refuse a concurrent creator.
            if os.name == "nt":
                os.rename(temporary, destination)
                temporary = None
            else:
                try:
                    os.link(temporary, destination)
                except OSError as error:
                    if error.errno not in {errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS}:
                        raise
                    # Some shared volumes allow exclusive creation but not
                    # hard links. Never substitute an overwriting rename.
                    _write_new(destination, data, 0o666)
            return "Created"

        current = destination.lstat()
        if (not os.path.samestat(existing, current) or existing.st_mode != current.st_mode
                or destination.read_bytes() != original):
            raise ValueError(f"workflow changed during update: {relative}")
        temporary.chmod(existing.st_mode & 0o777)
        os.replace(temporary, destination)
        temporary = None
        return "Updated"
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def run_init(args: argparse.Namespace) -> int:
    """Create an idempotent GitHub Actions integration without silent overwrite."""
    if not args.github:
        print("Error: select an initialization target", file=sys.stderr)
        return 2

    try:
        root = _git_root(Path.cwd())
        if root is None:
            raise ValueError("lintlang init must run inside a Git repository")
        scan_target = _scan_target(root, args.path)
    except (ValueError, OSError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    if args.advisory:
        workflow_path, template = _ADVISORY_WORKFLOW_PATH, _ADVISORY_WORKFLOW
    else:
        workflow_path, template = _WORKFLOW_PATH, _WORKFLOW
    destination = root / workflow_path
    content = _workflow(scan_target, template)
    try:
        action = _install_workflow(root, destination, content, args.force)
    except (OSError, UnicodeError):
        print(f"Error: could not read or write workflow: {workflow_path}", file=sys.stderr)
        return 1
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    if action == "Up to date":
        print(f"Up to date: {workflow_path} scans {scan_target.as_posix()}")
        return 0
    print(f"{action}: {workflow_path}")
    print(f"Scans: {scan_target.as_posix()}")
    print(f"Review before committing: {workflow_path}")
    print(f"Next: git status --short -- {workflow_path}")
    return 0
