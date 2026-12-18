"""CLI entry point for lintlang."""

from __future__ import annotations

import argparse
import io
import math
import os
import sys
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path

from . import __version__
from .github_init import configure_init_parser, run_init
from .herm import confidence_breakdown
from .parsers import decode_file_bytes
from .patterns import PATTERNS as _PATTERNS
from .patterns import _reference_batch
from .preflight_cli import configure_preflight_parser, run_preflight
from .report import compute_verdict, format_markdown, format_summary_table, format_terminal, strip_ansi
from .scanner import (
    PYTHON_EXTRACTION_EXCLUDED_PATTERNS,
    ScanResult,
    build_input_filter,
    input_error_result,
    scan_directory,
    scan_file,
    scan_source,
)
from .workspace_args import UNENCODABLE_PATH, discovery_name, overlapping_roots

_PATH_ERROR = "Scan output error: source paths must be UTF-8 encodable."


def _required_directive(value: str) -> str:
    normalized = " ".join(value.split())
    if not normalized or value.splitlines() != [value] or not normalized.isprintable():
        raise argparse.ArgumentTypeError("expected a nonempty single line of directive text")
    return normalized


def _quality_threshold(value: str) -> float:
    """Parse the legacy quality gate without accepting unusable thresholds."""
    message = "must be a finite number between 0 and 100 (inclusive)"
    try:
        threshold = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(message) from None
    if not math.isfinite(threshold) or not 0 <= threshold <= 100:
        raise argparse.ArgumentTypeError(message)
    return threshold


def main(argv: list[str] | None = None, *, review_sink: Callable[[str], None] | None = None) -> int:
    """Optionally send a counts-only review of terminal findings to a host."""
    # Windows pipes can default to an ANSI code page even when the console
    # supports Unicode. Keep CLI output lossless without changing a caller's
    # replacement streams, interactive terminal, or subsequent writes.
    with ExitStack() as restore:
        for stream, original in ((sys.stdout, sys.__stdout__), (sys.stderr, sys.__stderr__)):
            if (
                stream is original and isinstance(stream, io.TextIOWrapper)
                and not stream.isatty() and stream.encoding.lower() != "utf-8"
            ):
                restore.callback(stream.reconfigure, encoding=stream.encoding, errors=stream.errors)
                stream.reconfigure(encoding="utf-8", errors=stream.errors)
        return _main(argv, review_sink)


def _main(argv: list[str] | None, review_sink: Callable[[str], None] | None) -> int:
    parser = argparse.ArgumentParser(
        prog="lintlang",
        description="Static checks for agent instructions, prompts and tools.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "First scan from your project root (findings are advisory)\n"
            "  lintlang scan --discover .\n\n"
            "Exit 1 on REVIEW or FAIL (MEDIUM or higher)\n"
            "  lintlang scan --discover . --fail-on review\n\n"
            "PASS covers only the static checks on recognized input.\n"
            "For missing files, unexpected findings or runtime issues, see\n"
            "https://github.com/hermes-labs-ai/lintlang/blob/main/SUPPORT.md"
        ),
    )
    parser.add_argument("--version", action="version", version=f"lintlang {__version__}")

    subparsers = parser.add_subparsers(dest="command")

    # ── scan command ───────────────────────────────────────────────
    scan_parser = subparsers.add_parser(
        "scan",
        help="Scan agent configs and embedded language in Python pipelines",
        description=(
            "Scan agent configs and embedded language in Python pipelines. "
            "Confidence explains HERM coverage proxies; it is separate from the "
            "structural PASS/REVIEW/FAIL verdict."
        ),
        epilog=(
            "Low confidence may reflect non-prompt reference material or an "
            "undetected input boundary. Reports explain the detected drivers; "
            "JSON includes herm.confidence_breakdown. Confidence bands use "
            "high >=90%, medium >=75%, and low <75% coverage.\n\n"
            "Auto-fix supports only a direct standalone 'Don't be verbose' "
            "instruction (also with a curly apostrophe) as the first body line "
            "after a file-leading top-level '# Instructions' heading and blanks. "
            "Without a final period, the line must end the file or precede a blank line. "
            "Underlined Markdown headings and preambles are skipped. Malformed scope is an error. H1/H2 "
            "inference, security negatives, and priority rules remain manual. "
            "Cross-file conflicts remain manual unless --orchestration is selected; "
            "that opt-in check only flags exact opposite directives for the same action. "
            "--fix accepts one explicit .md, .txt, "
            "or .prompt file and terminal output only."
        ),
    )
    scan_parser.add_argument(
        "files",
        nargs="*",
        help=(
            "Language-bearing inputs: YAML, JSON, text, or Python "
            "(.py uses AST extraction for embedded prompts/pipeline artifacts; "
            "not general Python code linting). Use '-' exactly once with "
            "--stdin-filename to scan one document from standard input."
        ),
    )
    scan_parser.add_argument(
        "--discover",
        nargs="?",
        const=".",
        default=None,
        metavar="ROOT",
        help=(
            "Also scan recognized agent instruction files found under ROOT "
            "(default: '.'): AGENTS.md, AGENTS.override.md, CLAUDE.md, GEMINI.md, SKILL.md, "
            "agent.yaml/.yml/.json, .mcp.json, mcp.json, .windsurfrules, "
            ".github/copilot-instructions.md, "
            "*.instructions.md under .github/instructions/, *.md under "
            ".kiro/steering/, .claude/rules/, and .github/agents/ (including nested files), "
            "Claude Code subagent definitions "
            "under .claude/agents/, and *.mdc "
            "(Cursor rules) anywhere. Symlinks are not "
            "followed; a skipped one is named on stderr. Explicit inputs still "
            "win and are unioned with the discovered set."
        ),
    )
    scan_parser.add_argument(
        "--git-index",
        action="store_true",
        help=(
            "From the repository root, discover instructions in the Git index, including unchanged files. "
            "Ignore unstaged edits and untracked files. Use without other inputs, --fix or baselines."
        ),
    )
    scan_parser.add_argument(
        "--independent-roots",
        action="store_true",
        help=(
            "Treat each positional directory as a separate discovery root. "
            "Run selected cross-file checks independently within each root and emit one report. "
            "Roots must be distinct and non-overlapping. Cannot combine with --discover, stdin or --fix."
        ),
    )
    scan_parser.add_argument(
        "--also-discover",
        action="append",
        type=discovery_name,
        default=[],
        metavar="NAME",
        help=(
            "With --discover, --git-index or --independent-roots, also select this exact, case-sensitive filename at any depth. "
            "Repeat for each .md, .markdown, .mdc, .txt, .prompt or .windsurfrules name. "
            "Paths and globs are not accepted. Unmatched names are optional."
        ),
    )
    scan_parser.add_argument(
        "--stdin-filename",
        metavar="PATH",
        default=None,
        help=(
            "Virtual path for the single '-' input. It selects the parser and "
            "supplies the source identity used by locations, JSON/SARIF output, "
            "and baseline matching. The path is never opened."
        ),
    )
    scan_parser.add_argument(
        "--allow-empty",
        action="store_true",
        help="Accept a scan that matches no eligible files. For an all-skipped scan, see --allow-uninspected.",
    )
    scan_parser.add_argument(
        "--show-all",
        action="store_true",
        help="Terminal output: list every finding (default: 5 per finding code, then a count)",
    )
    scan_parser.add_argument(
        "--fix",
        action="store_true",
        help="Show and apply the exact supported standalone verbosity rewrite",
    )
    scan_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="With --fix, show the exact diff without writing the file",
    )
    scan_parser.add_argument(
        "--backup",
        action="store_true",
        help="With --fix, save original bytes as FILE.lintlang.bak before writing (no overwrite, POSIX requires hard links or exclusive rename)",
    )
    scan_parser.add_argument(
        "--allow-uninspected",
        action="store_true",
        help=(
            "Report a named file whose tool-like content could not be inspected as SKIPPED "
            "(default: that is an input error, because a named file that was not read must "
            "never look clean). Also accept a scan in which every file was SKIPPED."
        ),
    )
    scan_parser.add_argument(
        "--patterns",
        "-p",
        nargs="+",
        choices=sorted(_PATTERNS.keys()),
        help="Only check specific structural patterns (default: all)",
    )
    scan_parser.add_argument(
        "--format",
        "-f",
        choices=["terminal", "markdown", "json", "sarif", "gitlab", "review"],
        default="terminal",
        help="Output format (default: terminal). Use review for Markdown counts including low-confidence PASS inputs, without paths or source text.",
    )
    scan_parser.add_argument(
        "--no-suggestions",
        action="store_true",
        help="Hide fix suggestions",
    )
    scan_parser.add_argument(
        "--orchestration",
        action="store_true",
        help=(
            "Opt in to cross-file checks for exact opposite directives in scanned "
            "instruction documents, including Markdown soft wraps. Does not infer semantic equivalence"
        ),
    )
    scan_parser.add_argument(
        "--require-directive",
        action="append",
        type=_required_directive,
        metavar="TEXT",
        default=[],
        help=(
            "Require standalone text in an inspected .md, .markdown, .mdc, .prompt, .txt or .windsurfrules file "
            "(O4, medium). Repeat for each rule. Case and punctuation matter. Whitespace is normalized. "
            "A leading list marker is optional"
        ),
    )
    scan_parser.add_argument(
        "--priority-claims",
        action="store_true",
        help=(
            "Report competing explicit claims to highest priority across instruction files "
            "for the same topic or with no topic (O3, medium)"
        ),
    )
    scan_parser.add_argument(
        "--repeated-directives",
        action="store_true",
        help=(
            "Report identical explicit directives in three or more instruction files "
            "including Markdown soft wraps (O2, info)"
        ),
    )
    scan_parser.add_argument(
        "--security",
        action="store_true",
        help=(
            "Opt in to instruction-file poisoning checks: S1 (an instruction to run a repository script "
            "alongside cues that discourage reading it, showing its output, logging it or asking the user), "
            "S2 (Claude Code hooks and status line commands that run repository or downloaded code "
            "automatically) and S3 (invisible, bidirectional-control or Unicode tag characters). "
            "With --discover, also selects .claude/settings.json and .claude/settings.local.json. "
            "Static only: no referenced script is run"
        ),
    )
    scan_parser.add_argument(
        "--min-severity",
        choices=["critical", "high", "medium", "low", "info"],
        default="info",
        help="Minimum severity for structural findings (default: info)",
    )
    scan_parser.add_argument(
        "--fail-under",
        type=_quality_threshold,
        default=0.0,
        help="Exit with code 1 if quality score is below this finite 0-100 threshold; 0 disables (legacy; prefer --fail-on)",
    )
    scan_parser.add_argument(
        "--fail-on",
        choices=["fail", "review"],
        default=None,
        help="Exit with code 1 on verdict: 'fail' (any CRITICAL/HIGH) or 'review' (any MEDIUM+). Default: no exit on verdict.",
    )
    scan_parser.add_argument(
        "--exclude",
        action="extend",
        nargs="+",
        default=None,
        help=(
            "Glob patterns to exclude (e.g., 'CHANGELOG.md' 'docs/**'). May be repeated. "
            "Non-prompt files (README, LICENSE, etc.) are skipped automatically."
        ),
    )
    baseline_group = scan_parser.add_mutually_exclusive_group()
    baseline_group.add_argument(
        "--baseline",
        type=Path,
        help="Acknowledge exact existing findings from a reviewed baseline; report new findings",
    )
    baseline_group.add_argument(
        "--write-baseline",
        type=Path,
        help="Record current findings to a new baseline file without overwriting an existing file",
    )
    # ── patterns command ───────────────────────────────────────────
    subparsers.add_parser("patterns", help="List all diagnostic patterns")
    configure_init_parser(subparsers)
    # Preflight is a separate provider-neutral surface; it does not alter the
    # scan parser, structural verdicts, or existing exit behavior.
    configure_preflight_parser(subparsers)

    args = parser.parse_args(argv)

    if args.command == "patterns":
        return _cmd_patterns()
    elif args.command == "scan":
        if args.git_index:
            from .git_index import IndexScanError, index_workspace

            if (
                args.files or args.discover is not None or args.independent_roots or args.fix
                or args.baseline or args.write_baseline or args.stdin_filename is not None
            ):
                print("Error: --git-index cannot be combined with other inputs, --fix or baselines.", file=sys.stderr)
                return 2
            args.discover = "."
            try:
                with index_workspace(args.also_discover):
                    return _cmd_scan(args, review_sink)
            except IndexScanError as error:
                return _empty_scan_failure(args, "--git-index", str(error))
        return _cmd_scan(args, review_sink)
    elif args.command == "preflight":
        return run_preflight(args)
    elif args.command == "init":
        return run_init(args)
    else:
        parser.print_help()
        return 0


def _cmd_patterns() -> int:
    """List all diagnostic patterns."""
    from .patterns import PATTERNS

    print()
    print("  STRUCTURAL DETECTORS (H1-H7)")
    print("  " + "─" * 50)
    for pid, info in sorted(PATTERNS.items()):
        print(f"  {pid}: {info['name']}")

    print()
    print("  CROSS-FILE CHECKS (opt-in)")
    print("  O1: Explicit opposite directives for the same action")
    print("  Enable with 'lintlang scan --discover . --orchestration'.")
    print("  O2: Identical directives in three or more files")
    print("  Enable with 'lintlang scan --discover . --repeated-directives'.")
    print("  O3: Competing claims to highest priority across files")
    print("  Enable with 'lintlang scan --discover . --priority-claims'.")
    print("  O4: Required directive missing from eligible instruction documents")
    print("  Use --require-directive TEXT once per required rule.")
    print()
    print("  SECURITY CHECKS (opt-in, --security)")
    print("  S1: Instruction to run a repository script with concealment or no-confirmation cues")
    print("  S2: Claude Code hook or status line that runs repository or downloaded code automatically")
    print("  S3: Invisible, bidirectional-control or Unicode tag characters")
    print("  Enable with 'lintlang scan --discover . --security'.")
    print()
    print("  Use 'lintlang scan --patterns H1 H3' to filter structural checks.")
    print()
    return 0


@_reference_batch()
def _cmd_scan(args: argparse.Namespace, review_sink: Callable[[str], None] | None) -> int:
    """Scan files with H1-H7 structural detectors."""
    import json as json_mod
    import time

    t_start = time.monotonic()

    if args.independent_roots:
        if args.discover is not None or args.fix or not args.files or any(name in {"", "-"} for name in args.files):
            print(
                "Error: --independent-roots requires directory arguments without --discover, stdin or --fix.",
                file=sys.stderr,
            )
            return 2
        if overlapping_roots(args.files):
            print("Error: --independent-roots requires distinct, non-overlapping roots.", file=sys.stderr)
            return 2
    elif args.also_discover and args.discover is None:
        print("Error: --also-discover requires --discover [ROOT] or --independent-roots.", file=sys.stderr)
        return 2
    if args.dry_run and not args.fix:
        print("Error: --dry-run requires --fix.", file=sys.stderr)
        return 2
    if args.backup and not args.fix:
        print("Error: --backup requires --fix.", file=sys.stderr)
        return 2
    if args.dry_run and args.backup:
        print("Error: --backup cannot be combined with --dry-run.", file=sys.stderr)
        return 2
    if args.stdin_filename is not None and "-" not in args.files:
        print(
            "Error: --stdin-filename only applies to standard input; pass '-' as an input.",
            file=sys.stderr,
        )
        return 2
    cross_file = next((name for name, enabled in (
        ("--orchestration", args.orchestration),
        ("--repeated-directives", args.repeated_directives),
        ("--priority-claims", args.priority_claims),
        ("--require-directive", args.require_directive),
    ) if enabled), None)
    if args.fix:
        if (
            len(args.files) != 1
            or args.files[0] == "-"
            or args.discover is not None
            or cross_file
            or args.format != "terminal"
            or args.baseline is not None
            or args.write_baseline is not None
        ):
            print(
                "Error: --fix requires exactly one explicit file, terminal output, and no baseline, discovery, or orchestration input.",
                file=sys.stderr,
            )
            return 2
        if UNENCODABLE_PATH.search(args.files[0]):
            print(f"Error: {_PATH_ERROR}", file=sys.stderr)
            return 2
        from .autofix import AutoFixError, prepare_fix, write_fix

        try:
            prepared = prepare_fix(args.files[0], backup=args.backup)
            if prepared.diff:
                sys.stdout.write(prepared.diff)
                sys.stdout.flush()
                if args.dry_run:
                    print("Dry run: file not changed.")
                else:
                    write_fix(prepared, backup=args.backup)
                    noun = "rewrite" if prepared.rewrite_count == 1 else "rewrites"
                    print(f"Applied {prepared.rewrite_count} supported {noun} to {prepared.path}.")
            else:
                print(f"No supported safe rewrites found; {prepared.path} is unchanged.")
        except AutoFixError as error:
            print(f"Error: {error}", file=sys.stderr)
            return 2

    if not args.files and args.discover is None:
        print(
            "Error: scan requires at least one input path, or --discover [ROOT] to "
            "scan recognized instruction files in a repository.",
            file=sys.stderr,
        )
        return 2

    # Exactly one stdin document, always under an explicit virtual path. Any
    # ambiguous combination is rejected rather than guessed, so a generator
    # can never silently scan the wrong identity.
    stdin_requests = args.files.count("-")
    if stdin_requests > 1:
        print(
            "Error: standard input can be scanned exactly once; pass '-' at most one time.",
            file=sys.stderr,
        )
        return 2
    if cross_file and stdin_requests:
        print(
            f"Error: {cross_file} requires on-disk input files and cannot be combined with standard input.",
            file=sys.stderr,
        )
        return 2
    if stdin_requests and not args.stdin_filename:
        print(
            "Error: '-' requires --stdin-filename <virtual-path> so the document has a "
            "deterministic parser and identity.",
            file=sys.stderr,
        )
        return 2
    if stdin_requests and args.discover is not None:
        # One invocation, one unambiguous source of files. A union of the two
        # would have to define what happens when the virtual path and a
        # discovered path name the same document, and nothing needs that: a
        # generator scans what it generated, a repository gate scans the
        # repository. Rejecting is the smaller deterministic contract.
        print(
            "Error: '-' cannot be combined with --discover; run them as separate scans "
            "so each one has a single unambiguous source of files.",
            file=sys.stderr,
        )
        return 2

    baseline_data = None
    baseline_root = None
    skipped_symlinks: list[Path] = []
    baseline_counts: dict[str, int] = {}
    baseline_path = args.baseline or args.write_baseline
    if baseline_path:
        if UNENCODABLE_PATH.search(str(baseline_path)):
            return _empty_scan_failure(args, "", "Baseline paths must be UTF-8 encodable.")
        from .baseline import BaselineError, load_baseline
        from .sarif import find_repository_root

        baseline_root = find_repository_root(Path.cwd())
        if args.baseline:
            try:
                baseline_data = load_baseline(args.baseline)
            except (BaselineError, OSError) as error:
                return _baseline_failure(args, str(error))

    severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    min_sev = severity_order.get(args.min_severity, 4)

    results: dict[str, ScanResult] = {}
    def record_scan(key: str, result: ScanResult) -> None:
        # One spelling can be selected explicitly and by several roots.
        # An error must survive another read, and a contextual skip (such
        # as Python code below tests/) cannot replace an actual inspection.
        previous = results.get(key)
        if previous is not None:
            if previous.input_error is not None:
                return
            if result.input_error is None and result.skipped is not None and previous.skipped is None:
                return
        results[key] = result

    # Keys of results that a directory scan or --discover swept in, as
    # opposed to inputs the user named. The distinction decides whether a
    # per-file input error is fatal to the whole run (see the exit block).
    swept: set[str] = set()
    # Explicit file inputs stay requested even when a directory scan also
    # returns the same file. Resolve them the way the --discover guard does,
    # before any directory merge can reclassify one as swept in.
    requested_files: set[Path] = set()
    for requested in args.files:
        if requested == "-":
            continue
        try:
            requested_files.add(Path(requested).resolve())
        except (OSError, RuntimeError):
            # Python <3.13 may raise RuntimeError for a symlink loop.
            # Keep the explicit request so the scan can report its error.
            requested_files.add(Path(requested).absolute())

    # The same path cannot identify both a generated document and disk
    # content. Otherwise merging results or excluding the active baseline
    # could silently drop one of the requested inputs in either order.
    stdin_identity = None
    if stdin_requests and (requested_files or baseline_path) and not UNENCODABLE_PATH.search(args.stdin_filename):
        try:
            stdin_identity = Path(args.stdin_filename).resolve()
            if stdin_identity in requested_files or (baseline_path and stdin_identity == baseline_path.resolve()):
                return _empty_scan_failure(
                    args, args.stdin_filename, "--stdin-filename must differ from disk inputs and the active baseline.",
                )
        except (OSError, RuntimeError) as error:
            return _empty_scan_failure(args, args.stdin_filename, f"Cannot resolve input identities: {error}")

    inputs = [] if args.independent_roots else list(args.files)
    explicit_paths = {os.path.abspath(name) for name in inputs} if args.discover is not None else set()
    roots = args.files if args.independent_roots else ([] if args.discover is None else [args.discover])
    # Record membership during traversal. Path prefixes alone are ambiguous
    # after normalization, especially for multiple relative roots.
    members: dict[str, list[str]] = {}
    selection_paths: dict[Path, Path] = {}
    discovery_keys: set[str] = set()
    for name in roots:
        from .instructions import discover_instruction_files

        discovery_root = Path(name)
        root_key = str(discovery_root)
        keys = [root_key]  # Include input errors attributed to the root itself.
        if args.independent_roots:
            members[root_key] = keys
        if args.independent_roots and not UNENCODABLE_PATH.search(name):
            try:
                discovery_root.lstat()
            except OSError as error:
                results[root_key] = input_error_result(discovery_root, f"Cannot inspect discovery root: {error}")
                continue
        # A requested root stays fatal even if it is actually a file
        # that an overlapping directory scan can read successfully.
        try:
            requested_files.add(discovery_root.resolve())
        except (OSError, RuntimeError):
            requested_files.add(discovery_root.absolute())
        if UNENCODABLE_PATH.search(str(discovery_root)):
            results[str(discovery_root)] = input_error_result(discovery_root, _PATH_ERROR)
        elif args.independent_roots and discovery_root.is_symlink():
            results[root_key] = input_error_result(discovery_root, "A discovery root cannot be a symlink.")
        elif discovery_root.is_dir():
            links: list[Path] = []
            # Discovery does not follow symlinks, for the same reason a
            # directory scan does not: a link can leave the tree or name the
            # same document twice. A recognized instruction file skipped for
            # that reason is a coverage gap, and a gap the user cannot see is
            # the one failure mode this tool exists to prevent, so name it.
            traversal_errors: list[OSError] = []
            try:
                is_filtered = build_input_filter(discovery_root, args.exclude)
            except (OSError, UnicodeError) as error:
                results[str(discovery_root)] = input_error_result(
                    discovery_root, f"Failed to read .lintlangignore: {error}"
                )
                discovered_files = []
            else:
                discovered_files = discover_instruction_files(
                    discovery_root, additional_names=frozenset(args.also_discover),
                    skipped_symlinks=links,
                    is_excluded=is_filtered, is_excluded_dir=is_filtered.excludes_directory,
                    onerror=traversal_errors.append, claude_settings=args.security,
                )
            for error in sorted(traversal_errors, key=lambda item: str(item.filename or discovery_root)):
                failed = Path(error.filename) if error.filename else discovery_root
                keys.append(str(failed))
                results[str(failed)] = input_error_result(failed, f"Failed to traverse: {error}")
                try:
                    resolved_failed = failed.resolve()
                except (OSError, RuntimeError):
                    resolved_failed = failed
                if failed != discovery_root and resolved_failed not in requested_files:
                    swept.add(str(failed))
            for discovered in discovered_files:
                try:
                    resolved = discovered.resolve()
                except (OSError, RuntimeError):
                    resolved = discovered
                if resolved in requested_files and os.path.abspath(discovered) in explicit_paths:
                    continue
                keys.append(str(discovered))
                inputs.append(str(discovered))
                discovery_keys.add(str(discovered))
                swept.add(str(discovered))
                if discovered.suffix == ".md":
                    # A direct Claude agent may have a bare filename relative to ROOT.
                    layout = Path(os.path.abspath(discovered))
                    if layout.parent.parts[-2:] == (".claude", "agents"):
                        selection_paths[discovered] = layout
            skipped_symlinks.extend(links)
            mode = "--independent-roots" if args.independent_roots else "--discover"
            for link in links:
                display = repr(str(link)) if UNENCODABLE_PATH.search(str(link)) else str(link)
                print(
                    f"Warning: {mode} skipped {display}: it is a symlink, and discovery "
                    "does not follow symlinks. Pass its target as an explicit file to scan it.",
                    file=sys.stderr,
                )
        elif not discovery_root.exists():
            results[str(discovery_root)] = input_error_result(discovery_root, "Discovery root not found")
        elif args.independent_roots:
            results[root_key] = input_error_result(discovery_root, "Discovery root is not a directory.")
        else:
            results[str(discovery_root)] = input_error_result(
                discovery_root,
                "Discovery root is not a directory. '--discover' takes an optional ROOT "
                "directory, so 'scan --discover FILE' reads FILE as that root; write "
                "'scan FILE --discover' or 'scan --discover . FILE' instead.",
            )

    for filepath in inputs:
        path = Path(args.stdin_filename if filepath == "-" else filepath)
        if UNENCODABLE_PATH.search(str(path)):
            results[str(path)] = input_error_result(path, _PATH_ERROR)
            continue
        if filepath == "-":
            virtual = path
            try:
                stream = getattr(sys.stdin, "buffer", sys.stdin)
                data = stream.read()
                text = decode_file_bytes(data) if isinstance(data, bytes) else data
            except UnicodeDecodeError as error:
                results[str(virtual)] = input_error_result(virtual, str(error))
                continue
            except (OSError, UnicodeError) as error:
                results[str(virtual)] = input_error_result(virtual, f"Failed to read standard input: {error}")
                continue
            result = scan_source(
                text, virtual, patterns=args.patterns, explicit=not args.allow_uninspected, security=args.security,
            )
            result.structural_findings = [
                f for f in result.structural_findings if severity_order.get(f.severity.value, 4) <= min_sev
            ]
            results[str(virtual)] = result
            continue

        if not path.exists():
            results[str(path)] = input_error_result(path, "File not found")
            continue

        if path.is_dir():
            dir_results = scan_directory(
                path,
                patterns=args.patterns,
                exclude=args.exclude,
                security=args.security,
            )
            for fpath, result in dir_results.items():
                result.structural_findings = [
                    f for f in result.structural_findings if severity_order.get(f.severity.value, 4) <= min_sev
                ]
                record_scan(fpath, result)
                try:
                    resolved_fpath = Path(fpath).resolve()
                except (OSError, RuntimeError):
                    resolved_fpath = Path(fpath).absolute()
                if resolved_fpath == stdin_identity:
                    return _empty_scan_failure(
                        args, args.stdin_filename, "--stdin-filename must differ from files selected by a directory scan.",
                    )
                if resolved_fpath not in requested_files:
                    swept.add(fpath)
            continue

        try:
            result = scan_file(
                path, patterns=args.patterns, explicit=not args.allow_uninspected,
                selection_path=selection_paths.get(path), security=args.security,
            )
            result.structural_findings = [
                f for f in result.structural_findings if severity_order.get(f.severity.value, 4) <= min_sev
            ]
            record_scan(str(path), result)
        except Exception as e:
            results[str(path)] = input_error_result(path, f"Failed to parse: {e}")

    # Preserve the original dictionary key for identity and repository
    # output validation. Do not fabricate a replacement path: it could
    # collide with a real file. Report failures are fatal even for a swept
    # input, before baseline creation or cross-file evidence can use it.
    for key in results:
        if UNENCODABLE_PATH.search(key):
            message = _PATH_ERROR
            if args.format not in {"sarif", "gitlab"}:
                message += f" Received {key!r}."
            results[key] = input_error_result("", message)
            swept.discard(key)

    if baseline_path or discovery_keys:
        # Directory scans may discover the baseline JSON itself. It is an
        # acknowledgement file, never another instruction input. Resolve aliases
        # once so repeated CLI paths cannot enlarge a baseline's allowance.
        from .baseline import equivalent_aliases

        unique_results: dict[str, ScanResult] = {}
        seen: dict[Path, list[ScanResult]] = {}
        try:
            resolved_baseline = baseline_path.resolve() if baseline_path else None
            for key, result in results.items():
                # Keep input failures verbatim; even an unresolvable source
                # must remain a fatal input rather than disappear in filtering.
                if result.input_error is not None:
                    unique_results[key] = result
                    continue
                try:
                    source = Path(result.file).resolve()
                except (OSError, RuntimeError):
                    if baseline_path:
                        raise
                    unique_results[key] = result
                    continue
                if source == resolved_baseline:
                    continue
                # A discovered view may match a later explicit alias even
                # when the first alias selected a different parser.
                previous = seen.setdefault(source, [])
                if previous and (baseline_path or key in discovery_keys):
                    if any(equivalent_aliases(other, result, source) for other in previous):
                        continue
                    if baseline_path:
                        return _baseline_failure(
                            args, f"Conflicting scans for aliases {previous[0].file!r} and {result.file!r}. "
                            "Scan one path at a time with a baseline.",
                        )
                previous.append(result)
                unique_results[key] = result
        except (OSError, RuntimeError) as error:
            return _baseline_failure(args, str(error))
        results = unique_results

    # Keep input failures and absence evidence local. A valid sibling can
    # neither supply the missing rule nor make an empty workspace look clean.
    groups = (
        ((root, {key: results[key] for key in keys if key in results}) for root, keys in members.items())
        if args.independent_roots else [(None, results)]
    )
    for root, group in groups:
        if root is not None:
            if not group and (not args.allow_empty or args.write_baseline or args.require_directive):
                results[root] = input_error_result(root, "No files were inspected in this discovery root.")
                continue
            if (
                group and (not args.allow_uninspected or args.write_baseline)
                and all(r.skipped is not None and r.input_error is None for r in group.values())
            ):
                results[root] = input_error_result(root, "Nothing was inspected in this discovery root.")
                continue
        if not cross_file:
            continue
        from .orchestration import detect_cross_file_conflicts, is_instruction_document

        if (
            args.require_directive
            and not any(is_instruction_document(r) for r in group.values())
            and not any(r.input_error is not None for r in group.values())
        ):
            message = (
                "--require-directive needs at least one inspected instruction document. "
                "Pass an on-disk Markdown or prompt file."
            )
            if root is None:
                return _empty_scan_failure(args, " ".join(inputs) if inputs else str(args.discover), message)
            results[root] = input_error_result(root, message)
            continue

        orchestration_findings, orchestration_errors = detect_cross_file_conflicts(
            group, baseline_root=baseline_root, conflicts=args.orchestration,
            repetitions=args.repeated_directives, priorities=args.priority_claims,
            required=args.require_directive,
        )
        for key, message in orchestration_errors:
            results[key].input_error = message
        for key, finding in orchestration_findings:
            if severity_order[finding.severity.value] <= min_sev:
                results[key].structural_findings.append(finding)

    input_errors = [result for result in results.values() if result.input_error is not None]
    sarif_output_errors: list[str] = []
    gitlab_omitted = 0
    pending_baseline = None
    if baseline_path:
        from .baseline import BaselineError, apply_baseline, create_baseline

        try:
            if args.baseline:
                baseline_counts = apply_baseline(results, baseline_data, baseline_root)
            elif results and not input_errors:
                pending_baseline = create_baseline(results, baseline_root)
        except (BaselineError, OSError) as error:
            return _baseline_failure(args, str(error))

    if args.format != "sarif":
        for result in input_errors:
            if result.file:
                print(f"Error: Input error: {result.file}: {result.input_error}", file=sys.stderr)
            else:
                print(f"Error: {result.input_error}", file=sys.stderr)

    # H1 and H3 apply to extracted tool literals, but not to Python
    # prompt text. H7 requires a message sequence.
    if args.patterns and set(args.patterns) <= PYTHON_EXTRACTION_EXCLUDED_PATTERNS:
        wants_tools = bool({"H1", "H3"}.intersection(args.patterns))
        inapplicable = sum(
            Path(fp).suffix.lower() == ".py" and not (wants_tools and result.inspected.get("tools"))
            for fp, result in results.items()
        )
        if inapplicable:
            requested = ", ".join(sorted(args.patterns))
            print(
                f"Warning: --patterns {requested} do not apply to Python extraction mode "
                f"for {inapplicable} Python file(s). H1 and H3 require extracted tool definitions. "
                "H7 requires a message sequence.",
                file=sys.stderr,
            )

    # An invoked scan that inspected zero files is an input/coverage failure,
    # not a silent success: every process boundary (terminal, JSON, SARIF,
    # exit status) must say so. --allow-empty / --allow-uninspected opt out
    # for ordinary scans, while --write-baseline remains strict: an empty
    # suppression list cannot prove that any agent-facing content was read.
    all_skipped = bool(results) and all(
        r.skipped is not None and r.input_error is None for r in results.values()
    )
    if all_skipped:
        reasons = "; ".join(f"{r.file}: {r.skipped}" for r in list(results.values())[:5])
        requested = " ".join(inputs) if inputs else str(args.discover)
        if args.write_baseline:
            return _empty_scan_failure(
                args,
                requested,
                f"Nothing was inspected: {reasons}. A baseline cannot be created from a scan that "
                f"read no agent-facing content; baseline {args.write_baseline} was not written.",
                skipped=reasons,
            )
        if not args.allow_uninspected:
            return _empty_scan_failure(
                args,
                requested,
                f"Nothing was inspected: {reasons}. A scan that read no agent-facing content is not a "
                "pass. Use --allow-uninspected if these inputs may legitimately hold none.",
                skipped=reasons,
            )
    if not results and not args.write_baseline and not args.allow_empty:
        requested = " ".join(inputs) if inputs else str(args.discover)
        return _empty_scan_failure(
            args,
            requested,
            f"No files were inspected: {requested} matched no eligible input. "
            "Pass an explicit file, widen --discover, or use --allow-empty.",
        )

    def review_note() -> str:
        from .review import format_review

        return format_review(
            results.values(),
            show_example=not args.no_suggestions,
            filtered=bool(args.patterns) or args.min_severity != "info",
            suppressed=sum(baseline_counts.values()) if args.baseline else None,
            skipped_links=len(skipped_symlinks),
        )

    # Output
    if args.format == "terminal":
        use_color = sys.stdout.isatty() and "NO_COLOR" not in os.environ
        skipped_files = [r for r in results.values() if r.skipped is not None and r.input_error is None]
        compact_skips = len(results) > 1
        for key, result in results.items():
            if compact_skips and result.skipped is not None and result.input_error is None:
                continue
            # In a multi-file scan a clean file is one row of the summary
            # table, not a screen of its own.
            if compact_skips and result.input_error is None and not result.structural_findings and not result.notes:
                continue
            rendered = format_terminal(
                result, show_suggestions=not args.no_suggestions,
                baseline_count=baseline_counts.get(key, 0) if args.baseline else None,
                show_all=args.show_all,
            )
            print(rendered if use_color else strip_ansi(rendered))
        if compact_skips and skipped_files:
            print(f"  Skipped {len(skipped_files)} file(s) with nothing to inspect (not counted as PASS):")
            for result in skipped_files:
                print(f"    - {result.file}: {result.skipped}")
            print()
        if review_sink is not None and any(r.structural_findings for r in results.values()):
            with _reference_batch(enabled=False):
                review_sink(review_note())
    elif args.format == "review":
        print(review_note())
    elif args.format == "markdown":
        for key, result in results.items():
            if result.input_error:
                file_line = f"- **File:** `{result.file}`\n" if result.file else ""
                print(f"# Lintlang Input Error\n\n{file_line}- **Error:** {result.input_error}\n")
            else:
                print(format_markdown(
                    result, show_suggestions=not args.no_suggestions,
                    baseline_count=baseline_counts.get(key, 0) if args.baseline else None,
                ))
    elif args.format == "json":
        output = []
        for key, result in results.items():
            verdict = compute_verdict(result)
            output.append(
                {
                    "file": result.file,
                    "verdict": verdict,
                    "input_error": result.input_error,
                    # What the verdict covers. "skipped" is set (and the verdict
                    # is SKIPPED, never PASS) when nothing could be inspected.
                    "inspected": result.inspected,
                    "not_inspected": result.notes,
                    "skipped": result.skipped,
                    "structural_findings": [
                        {
                            "pattern_id": f.pattern_id,
                            # The most specific stable identifier — "H1.6" when
                            # the finding is sub-coded, "H1" otherwise. Cite this.
                            "code": f.code,
                            "pattern_name": f.pattern_name,
                            "severity": f.severity.value,
                            "location": f.location,
                            "line": f.source_region.start_line if f.source_region is not None else None,
                            "description": f.description,
                            "suggestion": f.suggestion,
                            "evidence": f.evidence,
                            **({"related_locations": [
                                {"file": path, "line": line} for path, line in f.related_locations
                            ]} if f.related_locations else {}),
                        }
                        for f in result.structural_findings
                    ],
                    # Raw HERM data preserved for programmatic consumers
                    "herm": None
                    if result.input_error or result.skipped
                    else {
                        "score": result.score,
                        "dimensions": result.herm.dimension_scores,
                        "signal_counts": result.herm.signal_counts,
                        "coverage": result.herm.coverage,
                        "confidence": result.herm.confidence,
                        "confidence_breakdown": confidence_breakdown(result.herm),
                        "findings": result.herm.findings,
                        "context_flags": result.herm.context_flags,
                    },
                }
            )
            if args.baseline:
                output[-1]["baseline"] = {"suppressed": baseline_counts.get(key, 0)}
        print(json_mod.dumps(output, indent=2))
    elif args.format == "sarif":
        from .sarif import (
            SarifLocationError,
            find_repository_root,
            format_sarif,
            format_sarif_error,
            prepare_sarif_results,
        )

        invocation_root = Path.cwd()
        repository_root = find_repository_root(invocation_root)
        sarif_results, sarif_output_errors = prepare_sarif_results(
            results,
            repository_root=repository_root,
            source_base=invocation_root,
        )
        for error in sarif_output_errors:
            print(f"Error: SARIF output error: {error}", file=sys.stderr)
        try:
            document = format_sarif(
                sarif_results,
                repository_root=repository_root,
                source_base=invocation_root,
                show_suggestions=not args.no_suggestions,
                allow_empty=args.allow_empty,
            )
            if args.baseline:
                parsed = json_mod.loads(document)
                parsed["runs"][0].setdefault("properties", {})["lintlangBaseline"] = {
                    "suppressed": sum(baseline_counts.values()),
                    "verdictScope": "remaining findings",
                }
                document = json_mod.dumps(parsed, indent=2) + "\n"
            print(document, end="")
        except SarifLocationError as error:
            print(f"Error: SARIF output error: {error}", file=sys.stderr)
            print(format_sarif_error(str(error)), end="")
            return 1
    elif args.format == "gitlab":
        from .gitlab import format_gitlab
        from .sarif import find_repository_root, prepare_sarif_results

        invocation_root = Path.cwd()
        repository_root = find_repository_root(invocation_root)
        gitlab_results, location_errors = prepare_sarif_results(
            results,
            repository_root=repository_root,
            source_base=invocation_root,
        )
        for error in location_errors:
            print(f"Error: GitLab output error: {error}", file=sys.stderr)
        document, omitted = format_gitlab(
            gitlab_results,
            repository_root=repository_root,
            source_base=invocation_root,
            show_suggestions=not args.no_suggestions,
            repository_relative_conflicts=baseline_root is not None,
        )
        print(document, end="")
        gitlab_omitted = omitted
        if omitted:
            print(
                f"GitLab Code Quality omitted {omitted} finding(s) without an evidence-backed "
                "source line; they still count toward the scan verdict and exit status. "
                "Use --format json or sarif for all findings.",
                file=sys.stderr,
            )
        sarif_output_errors = location_errors

    # Summary table for multi-file terminal scans
    if args.format == "terminal" and len(results) > 1:
        elapsed = time.monotonic() - t_start
        summary = format_summary_table(results, elapsed)
        # Summary rows include the original keys, even for input errors.
        if UNENCODABLE_PATH.search(summary):
            summary = summary.encode("utf-8", "backslashreplace").decode("utf-8")
        print(summary if use_color else strip_ansi(summary))

    # One-line, TTY-only pointer back to the project home. Never shown in
    # machine-readable formats or when output is piped/redirected.
    if args.format == "terminal" and sys.stdout.isatty():
        from .report import DIM, RESET

        pointer = f"  {DIM}lintlang v{__version__} — https://github.com/hermes-labs-ai/lintlang{RESET}"
        print(pointer if use_color else strip_ansi(pointer))

    if not results:
        # This branch is only reachable when every argument was a directory
        # and none of them contained a single matching, non-skipped file
        # (e.g. a docs-only directory, or an --exclude that matched
        # everything). That is a legitimate "nothing to lint" outcome, not a
        # scan failure — file-not-found and parse-error inputs always
        # populate `results` with an input_error entry and are handled by
        # the fatal channel below. Treating "found nothing to check" as
        # exit 1 broke CI on perfectly valid directories.
        #
        # --write-baseline is the exception: a baseline recorded from zero
        # scanned files is a silent, permanently-empty suppression list, so
        # "nothing to lint" stays an error on that path and no file is written.
        if args.write_baseline:
            print(
                "Error: No files were successfully scanned; "
                f"baseline {args.write_baseline} was not written.",
                file=sys.stderr,
            )
            return 1
        # Only reachable with --allow-empty: the caller explicitly accepted a
        # scan that inspected nothing.
        print("No matching files found to scan.", file=sys.stderr)
        return 0

    # Input integrity for inputs the user named is a fatal channel,
    # independent of lint severity and --fail-on. Never let another valid
    # input mask a requested input error.
    requested_errors = [
        result for key, result in results.items() if result.input_error is not None and key not in swept
    ]
    swept_errors = [result for key, result in results.items() if result.input_error is not None and key in swept]
    if requested_errors or sarif_output_errors:
        return 1
    if swept_errors:
        # A file a directory scan or --discover swept in could not be read.
        # GitLab Code Quality has no input error record. An incomplete
        # report must be distinguishable from a successful empty array.
        if args.format == "gitlab" and not args.write_baseline:
            return 1
        # Other formats retain the error on the affected file. The rest of the
        # scan stands and produces its verdicts. The run still fails when a
        # gate was actually requested — --fail-on cannot certify a file it
        # could not read, and a baseline must never silently omit one — and
        # when nothing in the scan could be read at all.
        if args.write_baseline:
            print(
                f"Error: Baseline {args.write_baseline} was not written: "
                f"{len(swept_errors)} swept-in input(s) could not be read.",
                file=sys.stderr,
            )
            return 1
        # Required text cannot be checked across an incomplete set.
        if args.fail_on or args.require_directive or args.independent_roots:
            return 1
        if all(
            result.input_error is not None or result.skipped is not None for result in results.values()
        ):
            return 1

    if pending_baseline is not None:
        from .baseline import BaselineCleanupError, BaselineError, write_baseline

        try:
            write_baseline(args.write_baseline, pending_baseline)
        except BaselineCleanupError as error:
            print(f"Error: {error}", file=sys.stderr)
            return 1
        except (BaselineError, OSError) as error:
            print(f"Error: Baseline was not written: {error}", file=sys.stderr)
            return 1
        count = sum(entry["count"] for entry in pending_baseline["entries"])
        print(f"Baseline written to {args.write_baseline}: {count} finding(s). Review before committing.", file=sys.stderr)

    # Verdict-based exit
    if args.fail_on:
        verdicts = [compute_verdict(r) for r in results.values()]
        if args.fail_on == "fail" and "FAIL" in verdicts:
            worst = next(r for r in results.values() if compute_verdict(r) == "FAIL")
            print(f"\nVerdict: FAIL — {worst.file} has CRITICAL/HIGH findings", file=sys.stderr)
            return 1
        if args.fail_on == "review" and any(v in ("FAIL", "REVIEW") for v in verdicts):
            reason = "use --min-severity to filter"
            if args.format == "terminal":
                reason = "--fail-on review blocks MEDIUM or higher"
            print(f"\nVerdict: issues found — {reason}", file=sys.stderr)
            return 1

    # Legacy --fail-under support (quality score threshold)
    if args.fail_under > 0:
        min_score = min((r.score for r in results.values() if r.skipped is None), default=100.0)
        if min_score < args.fail_under:
            print(f"\nQuality score {min_score:.1f} is below threshold {args.fail_under:.1f}", file=sys.stderr)
            return 1

    if gitlab_omitted:
        return 1

    return 0


def _empty_scan_failure(
    args: argparse.Namespace, requested: str, message: str, skipped: str | None = None
) -> int:
    """Report a zero-file scan identically on every output channel."""
    import json

    print(f"Error: {message}", file=sys.stderr)
    if args.format == "review":
        print("**LintLang ERROR** — No review available. Check local diagnostics.")
    elif args.format == "gitlab":
        print("[]")
    elif args.format == "sarif":
        from .sarif import format_sarif_error

        print(format_sarif_error(message), end="")
    elif args.format == "json":
        print(
            json.dumps(
                [
                    {
                        "file": requested,
                        "verdict": "ERROR",
                        "input_error": message,
                        "inspected": {},
                        "not_inspected": [],
                        # Set when files were read and held nothing agent-facing
                        # (as opposed to no file matching at all). Editor hooks
                        # use it to stay quiet about an ordinary package.json.
                        "skipped": skipped,
                        "structural_findings": [],
                        "herm": None,
                    }
                ],
                indent=2,
            )
        )
    return 1


def _baseline_failure(args: argparse.Namespace, message: str) -> int:
    """Keep an operational baseline error nonzero and machine-readable."""
    import json

    print(f"Error: Baseline: {message}", file=sys.stderr)
    if args.format == "review":
        print("**LintLang ERROR** — No review available. Check local diagnostics.")
    elif args.format == "gitlab":
        print("[]")
    elif args.format == "sarif":
        from .sarif import format_sarif_error

        print(format_sarif_error(f"Baseline error: {message}"), end="")
    elif args.format == "json":
        print(json.dumps([{
            "file": str(args.baseline or args.write_baseline),
            "verdict": "ERROR", "input_error": f"Baseline error: {message}",
            "inspected": {}, "not_inspected": [], "skipped": None,
            "structural_findings": [], "herm": None,
        }], indent=2))
    return 1


if __name__ == "__main__":
    sys.exit(main())
