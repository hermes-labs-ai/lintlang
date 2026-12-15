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

from .workspace_args import discovery_name, overlapping_roots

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

_PREVIEW_PIN = "10561e8f45db1058776a17f800025090bf342476"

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
          __LINTLANG_INPUTS__
          fail-on: __LINTLANG_THRESHOLD__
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
          __LINTLANG_INPUTS__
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
        action="append",
        help="Repository-relative file or directory. Repeat to scan several targets together",
    )
    parser.add_argument(
        "--cross-file-preview",
        action="store_true",
        help=(
            "Use the pinned unreleased Action for opposite directives, repetitions and priority claims. "
            "Requires explicit --path. Blocks on REVIEW or worse unless --advisory"
        ),
    )
    parser.add_argument(
        "--independent-roots",
        action="store_true",
        help="With --cross-file-preview, check each non-overlapping --path directory separately",
    )
    # Keep the existing argparse abbreviation for --advisory unambiguous.
    parser.add_argument("--a", dest="advisory", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        "--also-discover",
        action="append",
        default=[],
        type=discovery_name,
        metavar="NAME",
        help="With --independent-roots, also discover this literal filename. Repeat for each name",
    )
    parser.add_argument(
        "--require-directive",
        action="append",
        default=[],
        metavar="TEXT",
        help="With --cross-file-preview, require this standalone wording. Repeat for each rule",
    )
    # --c was already accepted as shorthand for --cross-file-preview.
    parser.add_argument("--c", dest="cross_file_preview", action="store_true", help=argparse.SUPPRESS)
    output = parser.add_mutually_exclusive_group()
    output.add_argument(
        "--stdout",
        action="store_true",
        help="Print only the generated YAML without reading or writing the workflow",
    )
    output.add_argument(
        "--check",
        action="store_true",
        help="Compare without writing or printing YAML. Exit 1 if the workflow is missing or differs",
    )
    output.add_argument(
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


def _literal_line(value: str, option: str) -> str:
    # YAML quoting alone does not prevent evaluation of Actions expressions.
    if not value.strip() or value.splitlines() != [value] or "${{" in value:
        raise ValueError(f"{option} must be a nonblank single line without GitHub expressions")
    return value


def _workflow(
    targets: list[str], template: str, preview_pin: str | None, required: list[str],
    workspace_names: list[str] | None,
) -> str:
    # Quoted YAML scalars preserve literal indentation, punctuation and
    # separators. The Action receives one newline-delimited string per list.
    key = "path" if len(targets) == 1 else "paths"
    if workspace_names is not None:
        key = "workspace-roots"
    inputs = [f"{key}: " + json.dumps("\n".join(targets), ensure_ascii=False)]
    if workspace_names:
        inputs.append("also-discover: " + json.dumps("\n".join(workspace_names), ensure_ascii=False))
    if preview_pin:
        # Generated advisory workflows have always reported to the log only.
        if template == _ADVISORY_WORKFLOW:
            inputs.append('job-summary: "false"')
        # Change only the Action revision, before inserting any user values.
        prefix, separator, rest = template.partition("hermes-labs-ai/lintlang@")
        _, body = rest.split("\n", 1)
        template = f"{prefix}{separator}{preview_pin} # unreleased main preview\n{body}"
        inputs.extend(f'{name}: "true"' for name in ("orchestration", "repeated-directives", "priority-claims"))
        if required:
            inputs.append("required-directives: " + json.dumps("\n".join(required), ensure_ascii=False))
    template = template.replace("__LINTLANG_THRESHOLD__", "review" if preview_pin else "fail")
    return template.replace("__LINTLANG_INPUTS__", "\n          ".join(inputs))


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


def _sync_workflow(root: Path, destination: Path, content: str, *, force: bool, check: bool) -> str:
    """Compare before staging any writes. Never upgrade a create to an overwrite."""
    _check_workflow_path(root, destination)
    try:
        existing = destination.lstat()
    except FileNotFoundError:
        existing = None
    relative = destination.relative_to(root)
    if existing is None:
        if check:
            raise ValueError(f"workflow is missing: {relative}")
    else:
        if not stat.S_ISREG(existing.st_mode):
            raise ValueError(f"workflow destination is not a file: {relative}")
        original = destination.read_bytes()
        if original.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n") == content:
            return "Up to date"
        if check:
            raise ValueError(f"workflow differs: {relative}")
        if not force:
            raise ValueError(f"{relative} already exists and differs. Review with --stdout or replace with --force")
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

    if args.also_discover and not args.independent_roots:
        print("Error: --also-discover requires --independent-roots", file=sys.stderr)
        return 2
    if args.independent_roots and not args.cross_file_preview:
        print("Error: --independent-roots requires --cross-file-preview", file=sys.stderr)
        return 2
    if args.require_directive and not args.cross_file_preview:
        print("Error: --require-directive requires --cross-file-preview", file=sys.stderr)
        return 2
    if args.cross_file_preview and not args.path:
        print("Error: --cross-file-preview requires at least one explicit --path", file=sys.stderr)
        return 2

    try:
        root = _git_root(Path.cwd())
        if root is None:
            raise ValueError("lintlang init must run inside a Git repository")
        targets: list[str] = []
        for requested in args.path or [None]:
            if requested is not None:
                _literal_line(requested, "--path")
            target = _scan_target(root, requested).as_posix()
            if not target.isprintable():
                raise ValueError("--path must resolve to printable text")
            targets.append(_literal_line(target, "--path"))
        preview_pin = _PREVIEW_PIN if args.cross_file_preview else None
        workspace_names = None
        if args.independent_roots:
            directories = [root / target for target in targets]
            if not all(path.is_dir() for path in directories):
                raise ValueError("--independent-roots requires directories for every --path")
            if overlapping_roots([str(path) for path in directories]):
                raise ValueError("--independent-roots requires distinct, non-overlapping directories")
            workspace_names = [_literal_line(name, "--also-discover") for name in args.also_discover]
        else:
            targets = list(dict.fromkeys(targets))
        required = []
        for value in args.require_directive:
            rule = " ".join(_literal_line(value, "--require-directive").split())
            if not rule.isprintable():
                raise ValueError("--require-directive must contain printable text")
            required.append(rule)
    except (ValueError, OSError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    if args.advisory:
        workflow_path, template = _ADVISORY_WORKFLOW_PATH, _ADVISORY_WORKFLOW
    else:
        workflow_path, template = _WORKFLOW_PATH, _WORKFLOW
    destination = root / workflow_path
    content = _workflow(targets, template, preview_pin, required, workspace_names)
    if args.stdout:
        try:
            sys.stdout.write(content)
        except (OSError, UnicodeError):
            print("Error: could not print workflow", file=sys.stderr)
            return 1
        return 0
    try:
        action = _sync_workflow(root, destination, content, force=args.force, check=args.check)
    except (OSError, UnicodeError):
        operation = "read" if args.check else "read or write"
        print(f"Error: could not {operation} workflow: {workflow_path}", file=sys.stderr)
        return 1
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    if args.check:
        print(f"Up to date: {workflow_path}")
        return 0
    if preview_pin:
        print(f"Cross-file preview: unreleased Action {preview_pin}")
    summary = ", ".join(targets)
    if action == "Up to date":
        print(f"Up to date: {workflow_path} scans {summary}")
        return 0
    print(f"{action}: {workflow_path}")
    print(f"Scans: {summary}")
    print(f"Review before committing: {workflow_path}")
    print(f"Next: git status --short -- {workflow_path}")
    return 0
