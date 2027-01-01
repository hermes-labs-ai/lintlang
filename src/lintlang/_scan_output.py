"""Scan report adapters. Keep rendering separate from coverage and exit policy."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .herm import confidence_breakdown
from .patterns import _reference_batch
from .report import (
    DIM,
    RESET,
    _single_line,
    compute_verdict,
    format_compact_terminal,
    format_markdown,
    format_summary_table,
    format_terminal,
    strip_ansi,
)
from .scanner import ScanResult, input_error_result
from .workspace_args import UNENCODABLE_PATH


@dataclass(frozen=True)
class ReportStatus:
    """Invalid locations block baseline writes. GitLab omissions still run verdict gates."""

    invalid_locations: bool = False
    omitted: int = 0


def _json_result(result: ScanResult, suppressed: int | None = None) -> dict:
    row = {
        "file": result.file,
        "verdict": compute_verdict(result),
        "input_error": result.input_error,
        "inspected": result.inspected,
        "not_inspected": result.notes,
        "skipped": result.skipped,
        "structural_findings": [
            {
                "pattern_id": f.pattern_id,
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
        "herm": None if result.input_error is not None or result.skipped is not None else {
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
    if suppressed is not None:
        row["baseline"] = {"suppressed": suppressed}
    return row


def scan_failure(
    args: argparse.Namespace, requested: str, message: str, skipped: str | None = None, *, diagnostic: str | None = None,
) -> int:
    """An aborted scan must still produce the requested machine-readable envelope."""
    print(f"Error: {diagnostic or message}", file=sys.stderr)
    if args.format == "review":
        print("**LintLang ERROR** — No review available. Check local diagnostics.")
    elif args.format == "gitlab":
        print("[]")
    elif args.format == "sarif":
        from .sarif import format_sarif_error

        # The reasons for a skip can hold source text and absolute paths.
        print(format_sarif_error("Nothing was inspected. See the scan log." if skipped else message), end="")
    elif args.format == "json":
        result = input_error_result(requested, message)
        # Editor hooks distinguish empty files from absent ones even on ERROR.
        result.skipped = skipped
        print(json.dumps([_json_result(result)], indent=2))
    return 1


def baseline_failure(args: argparse.Namespace, message: str) -> int:
    return scan_failure(
        args, str(args.baseline or args.write_baseline), f"Baseline error: {message}", diagnostic=f"Baseline: {message}"
    )


def _repository_report(
    args: argparse.Namespace, results: dict[str, ScanResult], suppressed: int | None,
) -> ReportStatus:
    """Both CI formats must validate against the same repository and source roots."""
    from .sarif import (
        SarifLocationError,
        find_repository_root,
        format_sarif,
        format_sarif_error,
        prepare_sarif_results,
    )

    invocation_root = Path.cwd()
    repository_root = find_repository_root(invocation_root)
    prepared, errors = prepare_sarif_results(results, repository_root=repository_root, source_base=invocation_root)
    label = "SARIF" if args.format == "sarif" else "GitLab"
    for error in errors:
        print(f"Error: {label} output error: {error}", file=sys.stderr)

    omitted = 0
    if args.format == "gitlab":
        from .gitlab import format_gitlab

        document, omitted = format_gitlab(
            prepared, repository_root=repository_root, source_base=invocation_root,
            show_suggestions=not args.no_suggestions,
            repository_relative_conflicts=bool(args.baseline or args.write_baseline),
        )
    else:
        try:
            document = format_sarif(
                prepared, repository_root=repository_root, source_base=invocation_root,
                show_suggestions=not args.no_suggestions, allow_empty=args.allow_empty,
            )
        except SarifLocationError as error:
            print(f"Error: SARIF output error: {error}", file=sys.stderr)
            print(format_sarif_error(str(error)), end="")
            return ReportStatus(invalid_locations=True)
        if suppressed is not None:
            parsed = json.loads(document)
            parsed["runs"][0].setdefault("properties", {})["lintlangBaseline"] = {
                "suppressed": suppressed,
                "verdictScope": "remaining findings",
            }
            document = json.dumps(parsed, indent=2) + "\n"

    print(document, end="")
    if omitted:
        print(
            f"GitLab Code Quality omitted {omitted} finding(s) without an evidence-backed "
            "source line; they still count toward the scan verdict and exit status. "
            "Use --format json or sarif for all findings.",
            file=sys.stderr,
        )
    return ReportStatus(invalid_locations=bool(errors), omitted=omitted)


def _terminal(
    args: argparse.Namespace,
    results: dict[str, ScanResult],
    baseline_counts: dict[str, int],
    started: float,
    review_sink: Callable[[str], None] | None,
    review_note: Callable[[], str],
    left_out: list[str],
    pruned: str,
) -> None:
    use_color = sys.stdout.isatty() and "NO_COLOR" not in os.environ
    if args.show_all:
        _terminal_details(args, results, baseline_counts, started, use_color)
    elif results:
        summary = format_compact_terminal(
            results, elapsed=time.monotonic() - started, show_suggestions=not args.no_suggestions,
            baseline_count=sum(baseline_counts.values()) if args.baseline else None,
        )
        print(summary if use_color else strip_ansi(summary))
    if left_out:
        shown = left_out if args.show_all else left_out[:2]
        more = f", and {len(left_out) - len(shown)} more (see --show-all)" if len(left_out) > len(shown) else ""
        print(f"  Not scanned, named as documentation ({len(left_out)}): {', '.join(map(_single_line, shown))}{more}")
    if args.show_all and pruned:
        print(f"  {_single_line(pruned)}")
    if review_sink is not None and any(r.structural_findings for r in results.values()):
        with _reference_batch(enabled=False):
            review_sink(review_note())
    if sys.stdout.isatty():
        pointer = f"  {DIM}lintlang v{__version__} — https://github.com/hermes-labs-ai/lintlang{RESET}"
        print(pointer if use_color else strip_ansi(pointer))


def _terminal_details(
    args: argparse.Namespace, results: dict[str, ScanResult], baseline_counts: dict[str, int],
    started: float, use_color: bool,
) -> None:
    skipped = []
    for key, result in results.items():
        if len(results) > 1 and result.input_error is None and result.skipped is not None:
            skipped.append(result)
            continue
        rendered = format_terminal(
            result, show_suggestions=not args.no_suggestions,
            baseline_count=baseline_counts.get(key, 0) if args.baseline else None,
            show_all=True,
        )
        print(rendered if use_color else strip_ansi(rendered))
    if skipped:
        print(f"  Skipped {len(skipped)} file(s) with nothing to inspect (not counted as PASS):")
        for result in skipped:
            print(f"    - {result.file}: {result.skipped}")
        print()
    if len(results) > 1:
        summary = format_summary_table(results, time.monotonic() - started)
        # Summary rows include the original keys, even for input errors.
        if UNENCODABLE_PATH.search(summary):
            summary = summary.encode("utf-8", "backslashreplace").decode("utf-8")
        print(summary if use_color else strip_ansi(summary))


def emit_report(
    args: argparse.Namespace,
    results: dict[str, ScanResult],
    *,
    baseline_counts: dict[str, int],
    skipped_links: int,
    started: float,
    review_sink: Callable[[str], None] | None,
    left_out: list[str],
    pruned: str,
) -> ReportStatus:
    suppressed = sum(baseline_counts.values()) if args.baseline else None

    def review_note() -> str:
        from .review import format_review

        return format_review(
            results.values(), show_example=not args.no_suggestions,
            filtered=bool(args.patterns) or args.min_severity != "info",
            suppressed=suppressed, skipped_links=skipped_links,
        )

    if args.format in {"sarif", "gitlab"}:
        return _repository_report(args, results, suppressed)
    if args.format == "terminal":
        _terminal(args, results, baseline_counts, started, review_sink, review_note, left_out, pruned)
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
        print(json.dumps([
            _json_result(result, baseline_counts.get(key, 0) if args.baseline else None)
            for key, result in results.items()
        ], indent=2))
    return ReportStatus()
