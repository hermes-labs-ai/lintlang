"""A Markdown handoff built only from counts and public rule identifiers."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable

from . import __version__
from .models import Severity
from .report import compute_verdict
from .scanner import ScanResult

# Only examples with an original and a repair in the public playground.
_EXAMPLES = {
    "H1.1": "Missing description",
    "H1.2": "Short description",
    "H1.3": "Vague opening verb",
    "H1.4": "Duplicate tool name",
    "H1.5": "Near-duplicate descriptions",
    "H1.6": "Unclear tool distinction",
    "H1.7": "Oversized skill description",
    "H1.8": "Missing skill trigger",
    "H1.9": "Invalid or mismatched skill name",
    "H2": "Missing constraints",
    "H3": "Schema and intent mismatch",
    "H4": "Context boundary erosion",
    "H5": "Implicit instruction failure",
    "H6": "Template format contract violation",
    "H7": "Role confusion",
    "P1": "Uncalibrated threshold",
    "P2": "Embedded scaffold",
}
_LABELS = {
    **_EXAMPLES,
    "H1": "Ambiguous description",
    "H4.5": "Missing referenced file",
    "O1": "Opposite directives",
    "O2": "Repeated directive",
    "O3": "Competing priorities",
    "O4": "Missing required directive",
    "S1": "Concealed script execution",
    "S2": "Auto-run hook executes code",
    "S3": "Hidden Unicode characters",
    "Other": "Unlisted rule",
}


def format_review(
    results: Iterable[ScanResult],
    *,
    show_example: bool,
    filtered: bool,
    suppressed: int | None,
    skipped_links: int,
) -> str:
    """Never interpolate a path, message, location, directive or diagnostic URL."""
    verdicts: Counter[str] = Counter()
    counts: Counter[tuple[Severity, str]] = Counter()
    low_pass = 0
    partial = False
    for result in results:
        verdict = compute_verdict(result)
        verdicts[verdict] += 1
        if verdict == "PASS" and result.herm.confidence == "low":
            low_pass += 1
        partial |= bool(result.notes)
        for finding in result.structural_findings:
            code = finding.code if finding.code in _LABELS else "Other"
            counts[finding.severity, code] += 1

    lines = [f"### LintLang {__version__} review", ""]
    if not verdicts:
        lines.append("No matching inputs. Nothing was inspected.")
    else:
        lines.append("Inputs by verdict: " + " · ".join(
            f"**{name}** {verdicts[name]}" for name in ("ERROR", "SKIPPED", "FAIL", "REVIEW", "PASS")
            if verdicts[name]
        ))
    if low_pass:
        lines.extend([
            "",
            f"Low HERM confidence among PASS inputs: **{low_pass} of {verdicts['PASS']}**. "
            "The wording matched few of the cues used to score coverage. "
            "Review those inputs manually before relying on the verdict.",
        ])
    if verdicts["ERROR"] or verdicts["SKIPPED"] or partial or skipped_links:
        lines.extend(["", "**Incomplete coverage.** Check local diagnostics before relying on these counts."])
    if filtered:
        lines.extend(["", "Pattern or severity filters applied."])
    if suppressed is not None:
        lines.extend(["", f"Baseline applied. Findings suppressed: {suppressed}."])

    if counts:
        lines.extend(["", "| Rule | Severity | Findings |", "| --- | --- | ---: |"])
        example = None
        for severity, code in sorted(counts, key=lambda key: (-key[0].score, key[1])):
            lines.append(f"| {code} · {_LABELS[code]} | {severity.value} | {counts[severity, code]} |")
            if example is None and code in _EXAMPLES:
                example = code
        if show_example and example:
            url = f"https://lintlang.ai/playground?example=rule-{example.lower()}#workbench"
            lines.extend(["", f"[Try a public {example} example]({url}) and compare the fix."])
    lines.extend(["", "Static results for the selected checks only. Check the command exit status separately."])
    return "\n".join(lines)
