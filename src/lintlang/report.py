"""Report generation — human-readable diagnostic output.

Supports:
- Terminal (colored, rich formatting with verdict + findings)
- Markdown (for export/sharing)

v0.2.0: Replaced numeric HERM score with PASS/REVIEW/FAIL verdict
based on structural findings severity.
"""

from __future__ import annotations

import re
from collections import Counter

from . import __version__
from .herm import confidence_breakdown
from .patterns import Finding, Severity
from .scanner import ScanResult, describe_inspected

_ANSI_ESCAPE = re.compile(r"\033\[[0-9;]*m")


def strip_ansi(value: str) -> str:
    """Return terminal-formatted text without ANSI styling."""
    return _ANSI_ESCAPE.sub("", value)


def _ansi_len(s: str) -> int:
    """Return the visible length of a string, ignoring ANSI escape codes."""
    return len(_ANSI_ESCAPE.sub("", s))


# ── ANSI Colors ────────────────────────────────────────────────────

COLORS = {
    Severity.CRITICAL: "\033[91m",  # bright red
    Severity.HIGH: "\033[31m",  # red
    Severity.MEDIUM: "\033[33m",  # yellow
    Severity.LOW: "\033[36m",  # cyan
    Severity.INFO: "\033[90m",  # gray
}
RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
BRIGHT_RED = "\033[91m"


def _severity_icon(severity: Severity) -> str:
    return {
        Severity.CRITICAL: "!!",
        Severity.HIGH: "!",
        Severity.MEDIUM: "~",
        Severity.LOW: "-",
        Severity.INFO: ".",
    }[severity]


def compute_verdict(value: ScanResult | list[Finding]) -> str:
    """Compute ERROR/PASS/REVIEW/FAIL without losing input-integrity state.

    Pass a :class:`ScanResult` when the input operation may have failed. A
    findings list remains accepted for compatibility after successful input.

    - ERROR: the ScanResult records an input error
    - FAIL: any CRITICAL or HIGH finding
    - REVIEW: any MEDIUM finding (no CRITICAL/HIGH)
    - PASS: only LOW/INFO findings or none
    """
    if isinstance(value, ScanResult):
        if value.input_error is not None:
            return "ERROR"
        if value.skipped is not None:
            return "SKIPPED"
        findings = value.structural_findings
    else:
        findings = value

    for f in findings:
        if f.severity in (Severity.CRITICAL, Severity.HIGH):
            return "FAIL"
    for f in findings:
        if f.severity == Severity.MEDIUM:
            return "REVIEW"
    return "PASS"


def _verdict_display(verdict: str) -> tuple[str, str]:
    """Return (icon, color) for a verdict."""
    return {
        "PASS": ("✅", GREEN),
        "SKIPPED": ("⏭️", DIM),
        "REVIEW": ("⚠️", YELLOW),
    }.get(verdict, ("❌", BRIGHT_RED))


def _severity_summary(findings: list[Finding]) -> str:
    """Build a compact severity count string like '2 CRITICAL, 1 HIGH, 3 MEDIUM'."""
    counts: dict[Severity, int] = {}
    for f in findings:
        counts[f.severity] = counts.get(f.severity, 0) + 1

    parts = []
    for sev in [Severity.CRITICAL, Severity.HIGH, Severity.MEDIUM, Severity.LOW, Severity.INFO]:
        if sev in counts:
            parts.append(f"{counts[sev]} {sev.value.upper()}")
    return ", ".join(parts) if parts else "0 findings"


def _confidence_lines(result: ScanResult, *, markdown: bool = False) -> list[str]:
    """Render the exact coverage proxies behind this result's HERM label."""
    breakdown = confidence_breakdown(result.herm)
    label = str(breakdown["label"])
    coverage = int(breakdown["coverage_percent"])
    thresholds = breakdown["confidence_thresholds"]
    band = {
        "high": f"high ≥{round(float(thresholds['high_minimum_coverage']) * 100)}%",
        "medium": f"medium ≥{round(float(thresholds['medium_minimum_coverage']) * 100)}%",
        "low": f"low <{round(float(thresholds['medium_minimum_coverage']) * 100)}%",
    }[label]
    drivers = breakdown["drivers"]
    if markdown:
        lines = [f"**Confidence:** {label} ({coverage}% coverage proxy; {band})"]
        if drivers:
            for driver in drivers:
                penalty = round(float(driver["coverage_penalty"]) * 100)
                lines.append(
                    f"- **{driver['id']}** (-{penalty} percentage points): "
                    f"{driver['reason']} {driver['guidance']}"
                )
        else:
            lines.append("No coverage-proxy deductions were triggered.")
        lines.append(str(breakdown["interpretation"]))
        return lines

    lines = [f"  Confidence: {label.upper()} ({coverage}% coverage proxy; {band})"]
    if drivers:
        for driver in drivers:
            title = "Primary driver" if driver["id"] == breakdown["primary_driver"] else "Driver"
            penalty = round(float(driver["coverage_penalty"]) * 100)
            lines.append(f"    {title}: {driver['reason']} (-{penalty} percentage points)")
            lines.append(f"      {driver['guidance']}")
    else:
        lines.append("    No coverage-proxy deductions were triggered.")
    lines.append(f"    {breakdown['interpretation']}")
    return lines


# ── Terminal Report ────────────────────────────────────────────────


MAX_SHOWN_PER_CODE = 5
MAX_TERMINAL_FINDINGS = 12
MAX_NOTICES_PER_KIND = 2


def _single_line(text: str) -> str:
    """Keep file names and source-derived text on one terminal line."""
    return text if text.isprintable() else repr(text)


def _compact_findings(
    findings: list[tuple[ScanResult, Finding]], show_suggestions: bool,
) -> list[str]:
    """Rank findings across files, preserving scan order within each severity."""
    lines = []
    shown: Counter[tuple[str, Severity]] = Counter()
    hidden: Counter[tuple[str, Severity]] = Counter()
    displayed = 0
    quiet: Counter[Severity] = Counter()
    for result, finding in sorted(findings, key=lambda pair: -pair[1].severity.score):
        severity = finding.severity
        key = finding.code, severity
        # An explicitly requested cross-file check can produce only INFO.
        if severity == Severity.LOW or (severity == Severity.INFO and not finding.related_locations):
            quiet[severity] += 1
            continue
        if displayed >= MAX_TERMINAL_FINDINGS or shown[key] >= MAX_SHOWN_PER_CODE:
            hidden[key] += 1
            continue
        shown[key] += 1
        displayed += 1
        if finding.ci_locations:
            where = _single_line(finding.location)
        else:
            where = _single_line(result.file)
            if finding.source_region is not None:
                where += f":{finding.source_region.start_line}"
            where += f"  {_single_line(finding.location)}"
        label = f"{COLORS[severity]}{_severity_icon(severity)} [{severity.name}]{RESET}"
        code = finding.sub_id or f"{finding.pattern_id}:"
        lines.append(f"  {label} {code} {where}  {_single_line(finding.description)}")
        if show_suggestions and finding.suggestion:
            lines.append(f"    {DIM}→ {_single_line(finding.suggestion)}{RESET}")
    if hidden:
        more = ", ".join(f"+ {n} more {code} [{level.name}]" for (code, level), n in hidden.items())
        lines.append(f"  {more}")
    if quiet:
        total = sum(quiet.values())
        counts = " and ".join(f"{n} {level.name}" for level, n in quiet.items())
        lines.append(
            f"  {counts} finding{'' if total == 1 else 's'} not shown. "
            f"Use --show-all to see {'it' if total == 1 else 'them'}."
        )
    return lines


def format_compact_terminal(
    results: dict[str, ScanResult], *, elapsed: float, show_suggestions: bool, baseline_count: int | None,
) -> str:
    """Show verdicts and the next findings to inspect before any coverage notes."""
    verdicts = Counter(compute_verdict(result) for result in results.values())
    findings = [(result, finding) for result in results.values() for finding in result.structural_findings]
    totals = _severity_summary([finding for _, finding in findings])
    lines = []
    if len(results) == 1:
        result = next(iter(results.values()))
        verdict = compute_verdict(result)
        icon, color = _verdict_display(verdict)
        if verdict == "SKIPPED":
            totals = "nothing inspected (this is not a PASS)"
        elif verdict == "ERROR":
            totals = "input error"
        lines.append(f"  {icon} {BOLD}{color}{verdict}{RESET} — {totals}")
        lines.append(f"  {_single_line(result.file)}")
        if result.input_error is None and result.skipped is None:
            lines.append(f"  Inspected: {describe_inspected(result.inspected)}")
    else:
        inspected = len(results) - verdicts["ERROR"] - verdicts["SKIPPED"]
        summary = ", ".join(
            f"{verdicts[key]} {key}" for key in ("ERROR", "SKIPPED", "FAIL", "REVIEW", "PASS") if verdicts[key]
        )
        lines.append(f"  {BOLD}SUMMARY{RESET} — {inspected} of {len(results)} inputs inspected in {elapsed:.2f}s")
        lines.append(f"  {summary} — {totals}")
    if baseline_count is not None:
        lines.append(f"  Baseline: {baseline_count} recorded finding(s) acknowledged; verdict covers remaining findings.")
    lines.extend(_compact_findings(findings, show_suggestions))
    counts: Counter[str] = Counter()

    def notice(kind: str, path: str, detail: str) -> None:
        counts[kind] += 1
        if counts[kind] <= MAX_NOTICES_PER_KIND:
            lines.append(f"  {kind}: {_single_line(path)} — {_single_line(detail)}")

    for result in results.values():
        if result.input_error:
            notice("Input error", result.file, result.input_error)
        elif result.skipped:
            # Counted apart: a broken file must not disappear among the
            # ordinary manifests that hold nothing to inspect.
            notice("SKIPPED, could not parse" if result.unparseable else "SKIPPED", result.file, result.skipped)
        for note in result.notes:
            notice("Not inspected", result.file, note)
    for kind, count in counts.items():
        if count > MAX_NOTICES_PER_KIND:
            lines.append(f"  {kind}: {count - MAX_NOTICES_PER_KIND} more (see --show-all)")
    lines.append("  Use --show-all for all findings, evidence and confidence details.")
    return "\n".join(lines)


def format_terminal(
    result: ScanResult,
    show_suggestions: bool = True,
    baseline_count: int | None = None,
    show_all: bool = False,
) -> str:
    """Format a ScanResult for terminal output with ANSI colors."""
    lines: list[str] = []
    findings = result.structural_findings
    verdict = compute_verdict(result)
    icon, vcolor = _verdict_display(verdict)

    # Header
    lines.append("")
    lines.append(f"{BOLD}  LINTLANG v{__version__}{RESET}")
    if result.file:
        lines.append(f"  {DIM}{result.file}{RESET}")
    lines.append(f"  {DIM}{'─' * 50}{RESET}")
    lines.append("")

    # Verdict
    if verdict == "SKIPPED":
        lines.append(f"  {icon} {BOLD}{verdict}{RESET} — nothing inspected (this is not a PASS)")
    else:
        lines.append(f"  {icon} {BOLD}{vcolor}{verdict}{RESET} — {_severity_summary(findings)}")
    if result.input_error is None and result.skipped is None:
        lines.append(f"  {DIM}Inspected: {describe_inspected(result.inspected)}{RESET}")
        lines.extend(_confidence_lines(result))
    for note in result.notes:
        lines.append(f"  {YELLOW}Not inspected: {note}{RESET}")
    if baseline_count is not None:
        lines.append(f"  Baseline: {baseline_count} recorded finding(s) acknowledged; verdict covers remaining findings.")
    lines.append("")

    if result.input_error is not None:
        lines.append(f"  {BRIGHT_RED}Input error: {result.input_error}{RESET}")
        lines.append("")
    elif result.skipped is not None:
        lines.append(f"  Nothing to inspect: {result.skipped}.")
        lines.append("")
    # Structural findings (H1-H7) — the main output
    elif findings:
        by_pattern: dict[str, list[Finding]] = {}
        for f in findings:
            by_pattern.setdefault(f.pattern_id, []).append(f)

        for pid in sorted(by_pattern.keys()):
            pattern_findings = by_pattern[pid]
            pattern_name = pattern_findings[0].pattern_name
            lines.append(f"  {BOLD}{pid}: {pattern_name}{RESET}")
            lines.append("")

            # A manifest with 27 undescribed tools has one problem, 27 times. Show
            # enough of each kind to act on and count the rest; JSON, SARIF and
            # --show-all always carry every finding.
            shown_per_kind: dict[tuple[str, Severity], int] = {}
            hidden: dict[tuple[str, Severity], list[Finding]] = {}
            for f in pattern_findings:
                kind_key = (f.code, f.severity)
                shown_per_kind[kind_key] = shown_per_kind.get(kind_key, 0) + 1
                if not show_all and shown_per_kind[kind_key] > MAX_SHOWN_PER_CODE:
                    hidden.setdefault(kind_key, []).append(f)
                    continue
                color = COLORS[f.severity]
                icon_f = _severity_icon(f.severity)
                # Print the sub-code. Without it every H1 result renders
                # identically, so the reader cannot tell "these two tools are
                # indistinguishable" from "this description opens with a vague
                # verb" — and a code documented as citable ("that's an H1.6")
                # never actually appears anywhere a human reads.
                code = f"{f.sub_id} " if f.sub_id else ""
                where = f.location
                if f.source_region is not None and result.file and not f.related_locations:
                    where = f"{result.file}:{f.source_region.start_line}  {DIM}{f.location}{RESET}"
                lines.append(
                    f"    {color}{icon_f} [{f.severity.value.upper()}]{RESET} "
                    f"{BOLD}{code}{RESET}{where}"
                )
                lines.append(f"      {f.description}")
                if f.evidence and not f.related_locations:
                    lines.append(f'      {DIM}Evidence: "{f.evidence}"{RESET}')
                if show_suggestions:
                    lines.append(f"      {DIM}→ {f.suggestion}{RESET}")
                lines.append("")

            for (code_key, severity), rest in hidden.items():
                where = ", ".join(f.location for f in rest[:6]) + (", ..." if len(rest) > 6 else "")
                lines.append(
                    f"    {COLORS[severity]}+ {len(rest)} more {code_key} [{severity.value.upper()}]{RESET} "
                    f"{DIM}{where}{RESET}"
                )
                lines.append(f"      {DIM}(--show-all lists every finding){RESET}")
                lines.append("")
    else:
        lines.append(f"  {GREEN}No structural issues found.{RESET}")
        lines.append("")

    lines.append(f"  {DIM}{'─' * 50}{RESET}")
    lines.append(f"  {DIM}lintlang v{__version__} | H1-H7 structural analysis | Zero LLM calls{RESET}")
    lines.append("")

    return "\n".join(lines)


# ── Markdown Report ────────────────────────────────────────────────


def format_markdown(
    result: ScanResult,
    show_suggestions: bool = True,
    baseline_count: int | None = None,
) -> str:
    """Format a ScanResult as a Markdown document."""
    lines: list[str] = []
    findings = result.structural_findings
    verdict = compute_verdict(result)

    if verdict == "PASS":
        verdict_md = "✅ **PASS**"
    elif verdict == "REVIEW":
        verdict_md = "⚠️ **REVIEW**"
    elif verdict == "FAIL":
        verdict_md = "❌ **FAIL**"
    elif verdict == "SKIPPED":
        verdict_md = "⏭️ **SKIPPED** (nothing inspected; not a PASS)"
    else:
        verdict_md = "❌ **ERROR**"

    lines.append("# Lintlang Report")
    lines.append("")
    if result.file:
        lines.append(f"**Source:** `{result.file}`")
        lines.append("")

    # Verdict
    lines.append(f"**Verdict:** {verdict_md} — {_severity_summary(findings)}")
    if result.input_error is None and result.skipped is None:
        lines.append("")
        lines.append(f"**Inspected:** {describe_inspected(result.inspected)}")
        lines.append("")
        lines.extend(_confidence_lines(result, markdown=True))
    for note in result.notes:
        lines.append("")
        lines.append(f"**Not inspected:** {note}")
    if baseline_count is not None:
        lines.append(f"**Baseline:** {baseline_count} recorded finding(s) acknowledged; verdict covers remaining findings.")
    lines.append("")

    # Structural findings
    if result.input_error is not None:
        lines.append(f"**Input error:** {result.input_error}")
        lines.append("")
    elif result.skipped is not None:
        lines.append(f"Nothing to inspect: {result.skipped}.")
        lines.append("")
    elif findings:
        lines.append("## Findings")
        lines.append("")

        by_pattern: dict[str, list[Finding]] = {}
        for f in findings:
            by_pattern.setdefault(f.pattern_id, []).append(f)

        for pid in sorted(by_pattern.keys()):
            pattern_findings = by_pattern[pid]
            pattern_name = pattern_findings[0].pattern_name
            lines.append(f"### {pid}: {pattern_name}")
            lines.append("")

            for f in pattern_findings:
                severity_badge = f"**[{f.severity.value.upper()}]**"
                code = f"{f.sub_id} " if f.sub_id else ""
                line_md = ""
                if f.source_region is not None and not f.related_locations:
                    line_md = f" (line {f.source_region.start_line})"
                lines.append(f"#### {severity_badge} {code}`{f.location}`{line_md}")
                lines.append("")
                lines.append(f"{f.description}")
                lines.append("")
                if f.evidence and not f.related_locations:
                    lines.append(f'> Evidence: *"{f.evidence}"*')
                    lines.append("")
                if show_suggestions:
                    lines.append(f"**Fix:** {f.suggestion}")
                    lines.append("")
    else:
        lines.append("No structural issues found.")
        lines.append("")

    lines.append("---")
    lines.append(f"*Generated by lintlang v{__version__} — H1-H7 structural analysis, zero LLM calls*")

    return "\n".join(lines)


# ── Summary Table ─────────────────────────────────────────────────


def _findings_compact(findings: list[Finding]) -> str:
    """Build compact findings summary like '2 high, 3 medium, 1 low'."""
    counts: dict[str, int] = {}
    for f in findings:
        key = f.severity.value.lower()
        counts[key] = counts.get(key, 0) + 1

    parts = []
    for sev in ["critical", "high", "medium", "low", "info"]:
        if sev in counts:
            parts.append(f"{counts[sev]} {sev}")
    return ", ".join(parts) if parts else "clean"


def _verdict_short(verdict: str) -> tuple[str, str]:
    """Return (display_text, color) for summary table verdict column."""
    return {
        "PASS": ("\u2705 PASS", GREEN),
        "REVIEW": ("\u26a0\ufe0f  REV", YELLOW),
        "FAIL": ("\u274c FAIL", BRIGHT_RED),
        "ERROR": ("\u274c ERROR", BRIGHT_RED),
        "SKIPPED": ("-  SKIP", DIM),
    }.get(verdict, ("\u274c ERROR", BRIGHT_RED))


def _summary_examples(results: dict[str, ScanResult]) -> list[str]:
    """Keep the next file to inspect visible after a long terminal table."""
    counts: dict[tuple[str, Severity], int] = {}
    examples: dict[tuple[str, Severity], tuple[str, int | None]] = {}
    errors = []
    for path, result in results.items():
        label = path if path.isprintable() else repr(path)
        if result.input_error is not None:
            errors.append(label)
            continue
        if result.skipped is not None:
            continue
        for finding in result.structural_findings:
            key = finding.code, finding.severity
            counts[key] = counts.get(key, 0) + 1
            line = finding.source_region.start_line if finding.source_region else None
            if key not in examples or (examples[key][1] is None and line is not None):
                examples[key] = label, line

    lines = []
    if errors:
        lines.append(f"  Input errors ({len(errors)})  {errors[0]}")
    if counts:
        lines.append("  Findings by severity and rule (one example each)")
        ranked = sorted(counts, key=lambda k: (-k[1].score, -counts[k], k[0]))
        for code, severity in ranked[:3]:
            path, line = examples[code, severity]
            location = f"{path}:{line}" if line is not None else path
            lines.append(f"  [{severity.value.upper()}] {code} ({counts[code, severity]})  {location}")
        if len(ranked) > 3:
            extra = len(ranked) - 3
            lines.append(f"  + {extra} more group{'s' if extra != 1 else ''} above")
    return lines


def format_summary_table(results: dict[str, ScanResult], elapsed: float) -> str:
    """Format a summary table when more than one input has a result."""
    if len(results) <= 1:
        return ""

    rows: list[tuple[str, str, str, str]] = []  # (file, verdict, color, findings)
    verdict_counts = {"PASS": 0, "REVIEW": 0, "FAIL": 0, "ERROR": 0, "SKIPPED": 0}

    for fpath, result in results.items():
        verdict = compute_verdict(result)
        verdict_counts[verdict] = verdict_counts.get(verdict, 0) + 1
        display, color = _verdict_short(verdict)
        if result.input_error is not None:
            findings_str = "input error"
        elif result.skipped is not None:
            findings_str = "nothing to inspect"
        else:
            findings_str = _findings_compact(result.structural_findings)
        rows.append((fpath, display, color, findings_str))

    # Column widths
    col_file = max(len(r[0]) for r in rows)
    col_file = max(col_file, 36)  # minimum width
    col_verdict = 10
    col_findings = max(len(r[3]) for r in rows)
    col_findings = max(col_findings, 23)

    # Also need room for footer text
    inspected = verdict_counts["PASS"] + verdict_counts["REVIEW"] + verdict_counts["FAIL"]
    footer_coverage = f"{inspected} of {len(results)} inputs inspected in {elapsed:.2f}s"
    col_file = max(col_file, len(footer_coverage))

    lines: list[str] = []
    lines.append("")
    lines.append(f"  {BOLD}SUMMARY{RESET}")
    lines.append("")

    # Top border
    lines.append(f"  \u250c{'─' * (col_file + 2)}\u252c{'─' * (col_verdict + 2)}\u252c{'─' * (col_findings + 2)}\u2510")
    # Header row
    lines.append(
        f"  \u2502 {BOLD}{'File':<{col_file}}{RESET} "
        f"\u2502 {BOLD}{'Verdict':<{col_verdict}}{RESET} "
        f"\u2502 {BOLD}{'Findings':<{col_findings}}{RESET} \u2502"
    )
    # Header separator
    lines.append(f"  \u251c{'─' * (col_file + 2)}\u253c{'─' * (col_verdict + 2)}\u253c{'─' * (col_findings + 2)}\u2524")

    # Data rows
    for fpath, display, color, findings_str in rows:
        lines.append(
            f"  \u2502 {fpath:<{col_file}} "
            f"\u2502 {color}{display}{RESET}{' ' * (col_verdict - len(display))} "
            f"\u2502 {findings_str:<{col_findings}} \u2502"
        )

    # Footer separator
    lines.append(f"  \u251c{'─' * (col_file + 2)}\u253c{'─' * (col_verdict + 2)}\u253c{'─' * (col_findings + 2)}\u2524")

    # Footer rows
    pass_str = f"{GREEN}{verdict_counts['PASS']} PASS{RESET}"
    rev_str = f"{YELLOW}{verdict_counts['REVIEW']} REV{RESET}"
    fail_str = f"{BRIGHT_RED}{verdict_counts['FAIL']} FAIL{RESET}"
    error_str = f"{BRIGHT_RED}{verdict_counts['ERROR']} ERROR{RESET}"

    # Row 1: coverage + PASS + cost
    cost_str = "$0.00 | 0 LLM calls"
    lines.append(
        f"  \u2502 {footer_coverage:<{col_file}} "
        f"\u2502 {pass_str}{' ' * (col_verdict - _ansi_len(pass_str))} "
        f"\u2502 {cost_str:<{col_findings}} \u2502"
    )
    # Row 2: blank + REV + blank
    lines.append(
        f"  \u2502 {'':<{col_file}} "
        f"\u2502 {rev_str}{' ' * (col_verdict - _ansi_len(rev_str))} "
        f"\u2502 {'':<{col_findings}} \u2502"
    )
    # Row 3: blank + FAIL + blank
    lines.append(
        f"  \u2502 {'':<{col_file}} "
        f"\u2502 {fail_str}{' ' * (col_verdict - _ansi_len(fail_str))} "
        f"\u2502 {'':<{col_findings}} \u2502"
    )
    if verdict_counts["ERROR"]:
        lines.append(
            f"  \u2502 {'':<{col_file}} "
            f"\u2502 {error_str}{' ' * (col_verdict - _ansi_len(error_str))} "
            f"\u2502 {'':<{col_findings}} \u2502"
        )

    if verdict_counts["SKIPPED"]:
        skip_str = f"{DIM}{verdict_counts['SKIPPED']} SKIP{RESET}"
        lines.append(
            f"  \u2502 {'':<{col_file}} "
            f"\u2502 {skip_str}{' ' * (col_verdict - _ansi_len(skip_str))} "
            f"\u2502 {'':<{col_findings}} \u2502"
        )

    # Bottom border
    lines.append(f"  \u2514{'─' * (col_file + 2)}\u2534{'─' * (col_verdict + 2)}\u2534{'─' * (col_findings + 2)}\u2518")
    lines.extend(_summary_examples(results))
    lines.append("")

    return "\n".join(lines)
