"""CLI entry point for lintlang."""

from __future__ import annotations

import argparse
import io
import math
import os
import sys
import time
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path

from . import __version__
from ._scan_inputs import PATH_ERROR, AliasError, IdentityError, ScanBatch
from ._scan_output import ReportStatus, baseline_failure, emit_report, scan_failure
from ._unrelated import SKIPPED_KINDS
from .coverage_cli import configure_coverage_parser, run_coverage
from .github_init import configure_init_parser, run_init
from .models import Severity
from .parsers import decode_file_bytes
from .patterns import PATTERNS as _PATTERNS
from .patterns import _reference_batch
from .preflight_cli import configure_preflight_parser, run_preflight
from .report import compute_verdict
from .scanner import (
    PYTHON_EXTRACTION_EXCLUDED_PATTERNS,
    ScanResult,
    input_error_result,
    scan_directory,
    scan_file,
    scan_source,
)
from .workspace_args import UNENCODABLE_PATH, discovery_name, overlapping_roots

_SEVERITIES = tuple(level.value for level in Severity)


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
            "undetected input boundary. See --show-all for details. "
            "JSON includes herm.confidence_breakdown. Confidence bands use "
            "high >=90%, medium >=75%, and low <75% coverage.\n\n"
            "Auto-fix supports only a direct standalone 'Don't be verbose' "
            "instruction (also with a curly apostrophe) as the first body line "
            "after a file-leading top-level '# Instructions' heading and blanks. "
            "Without a final period, the line must end the file or precede a blank line. "
            "Underlined Markdown headings and preambles are skipped. Malformed scope is an error. H1/H2 "
            "inference, security negatives, and priority rules remain manual. "
            "Cross-file conflicts remain manual unless --orchestration is selected; "
            "that opt-in check only flags direct opposite directives for the same action. "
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
            "under .claude/agents/, *.mdc "
            "(Cursor rules) anywhere, and the local instructions, commands, prompts, "
            "settings and hooks each host documents. Symlinks are not "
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
        help="Terminal output: include every finding, per-file details, evidence and confidence",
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
        help=(
            "Output format (default: terminal). Terminal reports show totals and the most serious findings first. "
            "Use review for Markdown counts including low-confidence PASS inputs, without paths or source text."
        ),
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
            "Opt in to cross-file checks for direct opposite directives in scanned "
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
        "--min-severity",
        choices=_SEVERITIES,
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
    configure_coverage_parser(subparsers)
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
                return scan_failure(args, "--git-index", str(error))
        return _cmd_scan(args, review_sink)
    elif args.command == "coverage":
        return run_coverage(args)
    elif args.command == "preflight":
        return run_preflight(args)
    elif args.command == "init":
        return run_init(args)
    else:
        parser.print_help()
        return 0


def _cmd_patterns() -> int:
    """List all diagnostic patterns."""
    print()
    print("  STRUCTURAL DETECTORS (H1-H7)")
    print("  " + "─" * 50)
    for pid, info in sorted(_PATTERNS.items()):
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
    print("  Use 'lintlang scan --patterns H1 H3' to filter structural checks.")
    print()
    return 0


def _scan_usage_error(args: argparse.Namespace, cross_file: str | None) -> str | None:
    """Validate every combination before reading stdin or attempting a rewrite."""
    if args.independent_roots:
        if args.discover is not None or args.fix or not args.files or any(name in {"", "-"} for name in args.files):
            return "--independent-roots requires directory arguments without --discover, stdin or --fix."
        if overlapping_roots(args.files):
            return "--independent-roots requires distinct, non-overlapping roots."
    elif args.also_discover and args.discover is None:
        return "--also-discover requires --discover [ROOT] or --independent-roots."
    if args.dry_run and not args.fix:
        return "--dry-run requires --fix."
    if args.backup and not args.fix:
        return "--backup requires --fix."
    if args.dry_run and args.backup:
        return "--backup cannot be combined with --dry-run."
    if args.stdin_filename is not None and "-" not in args.files:
        return "--stdin-filename only applies to standard input; pass '-' as an input."
    if args.fix:
        if (
            len(args.files) != 1 or args.files[0] == "-" or args.discover is not None or cross_file
            or args.format != "terminal" or args.baseline is not None or args.write_baseline is not None
        ):
            return "--fix requires exactly one explicit file, terminal output, and no baseline, discovery, or orchestration input."
        if UNENCODABLE_PATH.search(args.files[0]):
            return PATH_ERROR
    if not args.files and args.discover is None:
        return "scan requires at least one input path, or --discover [ROOT] to scan recognized instruction files in a repository."
    return _stdin_usage_error(args, cross_file)


def _stdin_usage_error(args: argparse.Namespace, cross_file: str | None) -> str | None:
    if "-" not in args.files:
        return None
    if args.files.count("-") > 1:
        return "standard input can be scanned exactly once; pass '-' at most one time."
    if cross_file:
        return f"{cross_file} requires on-disk input files and cannot be combined with standard input."
    if not args.stdin_filename:
        return "'-' requires --stdin-filename <virtual-path> so the document has a deterministic parser and identity."
    if args.discover is not None:
        return (
            "'-' cannot be combined with --discover; run them as separate scans "
            "so each one has a single unambiguous source of files."
        )
    return None


def _fix(args: argparse.Namespace) -> None:
    from .autofix import prepare_fix, write_fix

    prepared = prepare_fix(args.files[0], backup=args.backup)
    if not prepared.diff:
        print(f"No supported safe rewrites found; {prepared.path} is unchanged.")
        return
    sys.stdout.write(prepared.diff)
    sys.stdout.flush()
    if args.dry_run:
        print("Dry run: file not changed.")
        return
    write_fix(prepared, backup=args.backup)
    noun = "rewrite" if prepared.rewrite_count == 1 else "rewrites"
    print(f"Applied {prepared.rewrite_count} supported {noun} to {prepared.path}.")


def _read_stdin(path: Path, args: argparse.Namespace) -> ScanResult:
    try:
        data = getattr(sys.stdin, "buffer", sys.stdin).read()
        text = decode_file_bytes(data) if isinstance(data, bytes) else data
    except UnicodeDecodeError as error:
        return input_error_result(path, str(error))
    except (OSError, UnicodeError) as error:
        return input_error_result(path, f"Failed to read standard input: {error}")
    return scan_source(text, path, patterns=args.patterns, explicit=not args.allow_uninspected)


def _scan_paths(args: argparse.Namespace, batch: ScanBatch, levels: frozenset[Severity]) -> None:
    for name in batch.paths:
        path = Path(args.stdin_filename if name == "-" else name)
        if UNENCODABLE_PATH.search(str(path)):
            batch.results[str(path)] = input_error_result(path, PATH_ERROR)
        elif name == "-":
            batch.results[str(path)] = _read_stdin(path, args)
        elif not path.exists():
            batch.results[str(path)] = input_error_result(path, "File not found")
        elif path.is_dir():
            swept = scan_directory(
                path, patterns=args.patterns, exclude=args.exclude, left_out=batch.left_out, pruned=batch.pruned,
            )
            for key, result in swept.items():
                batch.record(key, result, from_directory=True)
        else:
            try:
                result = scan_file(
                    path, patterns=args.patterns, explicit=not args.allow_uninspected,
                    selection_path=batch.selection_paths.get(path),
                )
            except Exception as error:
                batch.results[str(path)] = input_error_result(path, f"Failed to parse: {error}")
            else:
                batch.record(str(path), result)
    batch.check_paths(args.format)
    # Filter exactly once per retained result, before comparing aliases.
    if args.min_severity != "info":
        for result in batch.results.values():
            result.structural_findings = [f for f in result.structural_findings if f.severity in levels]


def _all_skipped(results: dict[str, ScanResult]) -> bool:
    return bool(results) and all(r.skipped is not None and r.input_error is None for r in results.values())


def _uninspected(results: dict[str, ScanResult], args: argparse.Namespace, batch: ScanBatch) -> bool:
    """A scan that read nothing is an error unless the caller allows it."""
    if not _all_skipped(results):
        return False
    if args.write_baseline:
        return True
    return not args.allow_uninspected and not (args.allow_empty and all(map(batch.is_settings_only, results)))


def _check_groups(
    args: argparse.Namespace, batch: ScanBatch, baseline_root: Path | None, levels: frozenset[Severity], cross_file: str | None,
) -> int | None:
    results = batch.results
    for root, group in batch.groups():
        if root is not None:
            if not group and (not args.allow_empty or args.write_baseline or args.require_directive):
                results[root] = input_error_result(root, "No files were inspected in this discovery root.")
                continue
            if _uninspected(group, args, batch):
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
                return scan_failure(args, batch.description(args), message)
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
            if finding.severity in levels:
                results[key].structural_findings.append(finding)

    return None


def _relative(source: str) -> str:
    """Name a file from the working directory or its repository, never by an absolute path."""
    from .sarif import find_repository_root

    path = Path(os.path.realpath(source))
    for base in (Path.cwd(), find_repository_root(Path.cwd())):
        try:
            return path.relative_to(os.path.realpath(base)).as_posix()
        except ValueError:
            continue
    return path.name


def _coverage_failure(args: argparse.Namespace, batch: ScanBatch, input_errors: dict[str, ScanResult]) -> int | None:
    results = batch.results
    if args.format != "sarif":
        for result in input_errors.values():
            if result.file:
                print(f"Error: Input error: {result.file}: {result.input_error}", file=sys.stderr)
            else:
                print(f"Error: {result.input_error}", file=sys.stderr)

    unparsed = [_relative(r.file) for r in results.values() if r.unparseable and r.input_error is None]
    if unparsed and args.format != "terminal":
        shown = ", ".join(unparsed[:3]) + (", ..." if len(unparsed) > 3 else "")
        print(
            f"Warning: skipped {len(unparsed)} file(s) that could not be parsed: {shown}. "
            f"Each is {SKIPPED_KINDS}. The content was not checked",
            file=sys.stderr,
        )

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

    pruned = f" {batch.pruned_note()}." if args.show_all and batch.pruned else ""
    # A baseline recorded from zero inspected files would silently suppress
    # the evidence that the scan never read an agent-facing document.
    if _uninspected(results, args, batch):
        listed = list(results.values()) if args.show_all else list(results.values())[:5]
        reasons = "; ".join(f"{r.file}: {r.skipped}" for r in listed)
        if len(listed) < len(results):
            reasons += f"; and {len(results) - len(listed)} more skipped file(s), listed with --show-all"
        requested = batch.description(args)
        if args.write_baseline:
            detail = (
                "A baseline cannot be created from a scan that "
                f"read no agent-facing content; baseline {args.write_baseline} was not written."
            )
        else:
            detail = (
                "A scan that read no agent-facing content is not a "
                "pass. Use --allow-uninspected if these inputs may legitimately hold none."
            )
        return scan_failure(args, requested, f"Nothing was inspected: {reasons}. {detail}{pruned}", skipped=reasons)
    if not results and not args.write_baseline and not args.allow_empty:
        requested = batch.description(args)
        return scan_failure(
            args, requested, f"No files were inspected: {requested} matched no eligible input. "
            f"Pass an explicit file, widen --discover, or use --allow-empty.{pruned}",
        )
    return None


def _integrity_exit(
    args: argparse.Namespace, batch: ScanBatch, errors: dict[str, ScanResult], report: ReportStatus,
) -> int | None:
    """Resolve input and location failures before authorizing a baseline write."""
    results = batch.results
    if report.invalid_locations:
        return 1
    if not results:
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

    if any(key not in batch.swept for key in errors):
        return 1
    if not errors:
        return None
    # Only swept-in failures remain. An advisory scan may retain them if a
    # sibling was inspected and the format can represent input errors.
    if args.write_baseline:
        print(
            f"Error: Baseline {args.write_baseline} was not written: "
            f"{len(errors)} swept-in input(s) could not be read.",
            file=sys.stderr,
        )
        return 1
    if args.format == "gitlab" or args.fail_on or args.require_directive or args.independent_roots:
        return 1
    if all(r.input_error is not None or r.skipped is not None for r in results.values()):
        return 1
    return None


def _finish_scan(
    args: argparse.Namespace, results: dict[str, ScanResult], report: ReportStatus, pending_baseline: dict | None,
) -> int:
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

    if args.fail_on == "fail":
        worst = next((r for r in results.values() if compute_verdict(r) == "FAIL"), None)
        if worst is not None:
            print(f"\nVerdict: FAIL — {worst.file} has CRITICAL/HIGH findings", file=sys.stderr)
            return 1
    if args.fail_on == "review" and any(compute_verdict(r) in ("FAIL", "REVIEW") for r in results.values()):
        reason = "--fail-on review blocks MEDIUM or higher" if args.format == "terminal" else "use --min-severity to filter"
        print(f"\nVerdict: issues found — {reason}", file=sys.stderr)
        return 1

    # Legacy --fail-under support (quality score threshold)
    if args.fail_under > 0:
        min_score = min((r.score for r in results.values() if r.skipped is None), default=100.0)
        if min_score < args.fail_under:
            print(f"\nQuality score {min_score:.1f} is below threshold {args.fail_under:.1f}", file=sys.stderr)
            return 1

    return int(bool(report.omitted))


@_reference_batch()
def _cmd_scan(args: argparse.Namespace, review_sink: Callable[[str], None] | None) -> int:
    """Validate, select, inspect, report and only then commit baseline writes."""
    started = time.monotonic()
    cross_file = next((name for name, enabled in (
        ("--orchestration", args.orchestration),
        ("--repeated-directives", args.repeated_directives),
        ("--priority-claims", args.priority_claims),
        ("--require-directive", args.require_directive),
    ) if enabled), None)
    error_message = _scan_usage_error(args, cross_file)
    if error_message:
        print(f"Error: {error_message}", file=sys.stderr)
        return 2
    if args.fix:
        from .autofix import AutoFixError

        try:
            _fix(args)
        except AutoFixError as error:
            print(f"Error: {error}", file=sys.stderr)
            return 2

    baseline_path = args.baseline or args.write_baseline
    baseline_root = baseline_data = pending_baseline = None
    baseline_counts: dict[str, int] = {}
    if baseline_path:
        if UNENCODABLE_PATH.search(str(baseline_path)):
            return scan_failure(args, "", "Baseline paths must be UTF-8 encodable.")
        from .baseline import BaselineError, apply_baseline, create_baseline, load_baseline
        from .sarif import find_repository_root

        baseline_root = find_repository_root(Path.cwd())
        if args.baseline:
            try:
                baseline_data = load_baseline(args.baseline)
            except (BaselineError, OSError) as error:
                return baseline_failure(args, str(error))

    threshold = Severity(args.min_severity).score
    levels = frozenset(level for level in Severity if level.score >= threshold)
    try:
        batch = ScanBatch.select(args)
        _scan_paths(args, batch, levels)
    except IdentityError as error:
        return scan_failure(args, args.stdin_filename, str(error))

    try:
        batch.deduplicate(baseline_path)
    except (OSError, RuntimeError, AliasError) as error:
        return baseline_failure(args, str(error))

    failed = _check_groups(args, batch, baseline_root, levels, cross_file)
    if failed is not None:
        return failed
    results = batch.results
    input_errors = {key: r for key, r in results.items() if r.input_error is not None}
    if baseline_path:
        try:
            if args.baseline:
                baseline_counts = apply_baseline(results, baseline_data, baseline_root)
            elif results and not input_errors:
                pending_baseline = create_baseline(results, baseline_root)
        except (BaselineError, OSError) as error:
            return baseline_failure(args, str(error))

    failed = _coverage_failure(args, batch, input_errors)
    if failed is not None:
        return failed
    report = emit_report(
        args, results, baseline_counts=baseline_counts, skipped_links=batch.skipped_links,
        started=started, review_sink=review_sink, left_out=batch.left_out_names(),
        pruned=batch.pruned_note(),
    )
    early_exit = _integrity_exit(args, batch, input_errors, report)
    if early_exit is not None:
        return early_exit
    return _finish_scan(args, results, report, pending_baseline)


if __name__ == "__main__":
    sys.exit(main())
