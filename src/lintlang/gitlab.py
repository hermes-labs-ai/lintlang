"""GitLab Code Quality serialization for source-located repository findings."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import unquote

from .models import Finding, Severity
from .sarif import repository_artifact_uri
from .scanner import ScanResult

_SEVERITIES = {
    Severity.CRITICAL: "blocker",
    Severity.HIGH: "critical",
    Severity.MEDIUM: "major",
    Severity.LOW: "minor",
    Severity.INFO: "info",
}


def _conflict_peer(
    finding: Finding, primary: str, paths: Mapping[str, str],
) -> str:
    """Keep the peer path in an O1 identity, without either directive's line."""
    if finding.source_region is None:
        return finding.location
    # Anchor the exact primary location. Both filenames can contain colons
    # or " vs ", so splitting on the first delimiter is ambiguous.
    prefix = f"{primary}:{finding.source_region.start_line} vs "
    if finding.location.startswith(prefix):
        peer, _, line = finding.location[len(prefix):].rpartition(":")
        if peer and line.isdecimal():
            return paths.get(peer, peer)
    return finding.location


def format_gitlab(
    results: Mapping[str, ScanResult],
    *,
    repository_root: str | Path,
    source_base: str | Path | None = None,
    show_suggestions: bool = True,
    repository_relative_conflicts: bool = False,
) -> tuple[str, int]:
    """Return a Code Quality JSON array and the count lacking a source line.

    GitLab requires an integer line. An unlocated finding remains part of the
    scanner verdict, but cannot honestly be represented in this report.
    """
    # Two paths to one artifact can select different parsers. Keep the union
    # of their findings, counting a repeat only as often as it occurs in
    # a single view. Include unlocated findings in the same accounting.
    merged: dict[tuple, tuple[str, Finding, str]] = {}
    paths = {
        Path(result.file or key).as_posix(): unquote(repository_artifact_uri(
            result.file or key, repository_root=repository_root, source_base=source_base,
        ))
        for key, result in results.items() if result.input_error is None
    }
    for key, result in results.items():
        if result.input_error is not None:
            continue
        source = Path(result.file or key).as_posix()
        path = paths[source]
        counts: Counter[tuple] = Counter()
        for finding in result.structural_findings:
            # Python extractor locations carry the invocation path and source
            # line. Neither belongs in a fingerprint that tracks an unchanged
            # violation after preceding source lines move.
            location = finding.location
            if finding.ci_locations:
                # A rejected peer cannot contribute even its quoted directive.
                if any(peer not in paths for peer, _ in finding.ci_locations):
                    continue
                peers = sorted(paths[peer] for peer, _ in finding.ci_locations)
                # Keep the existing O1 identity (one path, without a line).
                location = peers[0] if finding.code == "O1" else json.dumps(peers)
            elif finding.code == "O1":
                # Older callers may supply only the display location.
                if repository_relative_conflicts:
                    location = _conflict_peer(finding, path, {})
                else:
                    location = _conflict_peer(finding, source, paths)
            elif Path(result.file).suffix.lower() == ".py" and location.startswith(f"{result.file}:"):
                location = "python-source"
            line = finding.source_region.start_line if finding.source_region else None
            signature = (path, finding.code, location, finding.description, finding.severity, line)
            counts[signature] += 1
            occurrence = (signature, counts[signature])
            previous = merged.get(occurrence)
            if previous is None or finding.suggestion > previous[1].suggestion:
                merged[occurrence] = (path, finding, location)

    located = [row for row in merged.values() if row[1].source_region is not None]
    omitted = len(merged) - len(located)
    located.sort(key=lambda item: (
        item[0], item[1].source_region.start_line, item[1].code,
        item[1].description, item[2], item[1].severity.value, item[1].suggestion,
    ))
    occurrences: Counter[tuple[str, str, str, str]] = Counter()
    entries: list[dict[str, object]] = []
    for path, finding, location in located:
        line = finding.source_region.start_line
        base = (path, finding.code, location, finding.description)
        ordinal = occurrences[base]
        occurrences[base] += 1
        identity = json.dumps(
            [*base, ordinal],
            ensure_ascii=True,
            separators=(",", ":"),
        ).encode("utf-8")
        description = finding.description
        if finding.ci_locations:
            references = sorted((paths[peer], number) for peer, number in finding.ci_locations)
            label = " Opposing directive at " if finding.code == "O1" else " Also in "
            description += label + ", ".join(f"{peer}:{number}" for peer, number in references) + "."
        if show_suggestions and finding.suggestion:
            description += f" Suggested action: {finding.suggestion}"
        entries.append({
            "description": description,
            "check_name": finding.code,
            "fingerprint": hashlib.sha256(identity).hexdigest(),
            "severity": _SEVERITIES[finding.severity],
            "location": {"path": path, "lines": {"begin": line}},
        })
    return json.dumps(entries, indent=2) + "\n", omitted
