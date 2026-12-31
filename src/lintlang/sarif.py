"""Deterministic SARIF 2.1.0 serialization for repository scans."""

from __future__ import annotations

import json
import ntpath
import os
import re
from collections.abc import Mapping
from pathlib import Path, PureWindowsPath
from typing import Any
from urllib.parse import quote

from . import __version__
from ._unrelated import SKIPPED_KINDS
from .patterns import Finding, Severity
from .scanner import ScanResult, input_error_result

SARIF_SCHEMA_URI = (
    "https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/"
    "schemas/sarif-schema-2.1.0.json"
)

# Only published guides. Never interpolate a finding or source path into a URL.
_RULE_HELP = {
    code: f"https://lintlang.ai/rules/{code.lower()}"
    for code in (
        "H1", "H1.1", "H1.2", "H1.3", "H1.4", "H1.5", "H1.6", "H1.7", "H1.8", "H1.9",
        "H2", "H3", "H4", "H4.5", "H5", "H6", "H7", "P1", "P2",
    )
}

_WINDOWS_ABSOLUTE = re.compile(r"^[A-Za-z]:[\\/]")
_LEVELS = {
    Severity.CRITICAL: "error",
    Severity.HIGH: "error",
    Severity.MEDIUM: "warning",
    Severity.LOW: "note",
    Severity.INFO: "note",
}


class SarifLocationError(ValueError):
    """Raised when a source cannot be represented as a repository URI."""


def find_repository_root(start: str | Path) -> Path:
    """Find the nearest Git worktree root, falling back to the start directory."""
    current = Path(start).resolve(strict=False)
    if not current.is_dir():
        current = current.parent
    for candidate in (current, *current.parents):
        if (candidate / ".git").exists():
            return candidate
    return current


def _windows_relative(source: str, root: str, source_base: str | None) -> str:
    root_path = PureWindowsPath(ntpath.normpath(root))
    base_path = PureWindowsPath(ntpath.normpath(source_base or root))
    source_path = PureWindowsPath(source)
    if not source_path.is_absolute():
        source_path = base_path / source_path
    source_path = PureWindowsPath(ntpath.normpath(str(source_path)))
    try:
        relative = source_path.relative_to(root_path)
    except ValueError as error:
        raise SarifLocationError("SARIF sources must be inside the repository root") from error
    return relative.as_posix()


def repository_artifact_uri(
    source: str | Path,
    *,
    repository_root: str | Path,
    source_base: str | Path | None = None,
) -> str:
    """Return a URI-encoded, repository-relative POSIX artifact URI.

    Resolve native paths so links and drive aliases identify the committed
    source file. Reject targets outside the selected repository root.
    """
    source_text = str(source)
    root_text = str(repository_root)
    # Only foreign Windows paths need a purely lexical comparison.
    if os.name != "nt" and (_WINDOWS_ABSOLUTE.match(source_text) or _WINDOWS_ABSOLUTE.match(root_text)):
        relative = _windows_relative(
            source_text,
            root_text,
            str(source_base) if source_base is not None else None,
        )
    else:
        try:
            root_path = Path(repository_root).resolve(strict=False)
            base_path = Path(source_base).resolve(strict=False) if source_base is not None else root_path
            source_path = Path(source)
            if not source_path.is_absolute():
                source_path = base_path / source_path
            source_path = source_path.resolve(strict=False)
        except (OSError, RuntimeError, ValueError) as error:
            # Path.resolve can raise RuntimeError on a symlink loop before
            # Python 3.13. Keep private paths out of execution notifications.
            raise SarifLocationError("SARIF sources must have resolvable paths") from error
        try:
            relative = source_path.relative_to(root_path).as_posix()
        except ValueError as error:
            raise SarifLocationError("SARIF sources must be inside the repository root") from error
    if not relative or relative == ".":
        raise SarifLocationError("SARIF sources must identify a file inside the repository root")
    try:
        return quote(relative, safe="/-._~")
    except UnicodeEncodeError as error:
        # A replacement character would identify a different source file.
        raise SarifLocationError("SARIF sources must have UTF-8 encodable paths") from error


def _message(finding: Finding, show_suggestions: bool) -> str:
    if show_suggestions and finding.suggestion:
        return f"{finding.description} Suggested action: {finding.suggestion}"
    return finding.description


def _rule(finding: Finding) -> dict[str, object]:
    rule: dict[str, object] = {
        "id": finding.code,
        "shortDescription": {"text": finding.pattern_name},
    }
    if finding.code in _RULE_HELP:
        rule["helpUri"] = _RULE_HELP[finding.code]
    return rule


def _result(
    finding: Finding,
    artifact_uri: str,
    *,
    show_suggestions: bool,
) -> dict[str, object]:
    physical_location: dict[str, object] = {
        "artifactLocation": {"uri": artifact_uri},
    }
    if finding.source_region is not None:
        region: dict[str, int] = {"startLine": finding.source_region.start_line}
        if finding.source_region.end_line != finding.source_region.start_line:
            region["endLine"] = finding.source_region.end_line
        physical_location["region"] = region
    return {
        "ruleId": finding.code,
        "level": _LEVELS[finding.severity],
        "message": {"text": _message(finding, show_suggestions)},
        "locations": [{"physicalLocation": physical_location}],
    }


def prepare_sarif_results(
    results: Mapping[str, ScanResult],
    *,
    repository_root: str | Path,
    source_base: str | Path | None = None,
) -> tuple[dict[str, ScanResult], list[str]]:
    """Convert unrepresentable sources to per-input errors before serialization."""
    prepared: dict[str, ScanResult] = {}
    errors: list[str] = []
    for path, scan_result in results.items():
        try:
            repository_artifact_uri(
                scan_result.file or path,
                repository_root=repository_root,
                source_base=source_base,
            )
        except SarifLocationError as error:
            message = str(error)
            errors.append(message)
            prepared[path] = input_error_result(scan_result.file or path, message)
            continue
        prepared[path] = scan_result
    return prepared, errors


def _safe_input_error(message: str) -> str:
    """Map scanner failures to stable SARIF notifications without source evidence."""
    if message == "File not found":
        return message
    if message.startswith("Failed to parse:"):
        return "Input could not be parsed"
    if message.startswith("File scan requires a file:"):
        return "Input is not a regular file"
    if message.startswith("Failed to traverse:"):
        return "Input directory could not be traversed"
    if message.startswith("SARIF sources must"):
        return message
    return "Input could not be inspected"


def format_sarif(
    results: Mapping[str, ScanResult],
    *,
    repository_root: str | Path,
    source_base: str | Path | None = None,
    show_suggestions: bool = True,
    allow_empty: bool = False,
) -> str:
    """Serialize scan results as canonical, evidence-minimal SARIF JSON.

    ``allow_empty`` mirrors the CLI's ``--allow-empty``: the caller has stated
    that a scan inspecting zero files is an acceptable outcome, so the report
    must not contradict the exit status by declaring the run unsuccessful.
    """
    rules: dict[str, dict[str, object]] = {}
    sarif_results: list[tuple[tuple[object, ...], dict[str, object]]] = []
    errors: list[str] = []
    partial_inspection = False
    artifacts: dict[str, str] = {}
    valid_results: list[tuple[str, ScanResult]] = []
    unparsed: list[str] = []

    for path, scan_result in results.items():
        if scan_result.input_error is not None:
            errors.append(_safe_input_error(scan_result.input_error))
            continue
        try:
            artifact_uri = repository_artifact_uri(
                scan_result.file or path,
                repository_root=repository_root,
                source_base=source_base,
            )
        except SarifLocationError as error:
            errors.append(str(error))
            continue
        artifacts[Path(scan_result.file or path).as_posix()] = artifact_uri
        valid_results.append((artifact_uri, scan_result))

    for artifact_uri, scan_result in valid_results:
        # Notes cover unread content, even in an otherwise skipped manifest.
        # A routine skip (for example test code) does not itself imply a gap.
        if scan_result.notes:
            partial_inspection = True
        if scan_result.unparseable and scan_result.skipped is not None:
            unparsed.append(artifact_uri)
        for finding in scan_result.structural_findings:
            # Use only validated repository URIs. A rejected input already
            # fails the invocation, and a partial group would misstate the evidence.
            if any(peer not in artifacts for peer, _ in finding.ci_locations):
                continue
            candidate_rule = _rule(finding)
            existing_rule = rules.get(finding.code)
            if existing_rule is None or json.dumps(candidate_rule, sort_keys=True) < json.dumps(
                existing_rule, sort_keys=True
            ):
                rules[finding.code] = candidate_rule
            item = _result(finding, artifact_uri, show_suggestions=show_suggestions)
            if finding.ci_locations:
                item["relatedLocations"] = [
                    {
                        "id": index,
                        "physicalLocation": {
                            "artifactLocation": {"uri": artifacts[peer]},
                            "region": {"startLine": line},
                        },
                    }
                    for index, (peer, line) in enumerate(finding.ci_locations, start=1)
                ]
            region = finding.source_region
            sort_key = (
                artifact_uri,
                region.start_line if region else 0,
                region.end_line if region else 0,
                finding.code,
                finding.description,
                finding.suggestion if show_suggestions else "",
                tuple((artifacts[peer], line) for peer, line in finding.ci_locations),
            )
            sarif_results.append((sort_key, item))

    if not results and not allow_empty:
        errors.append("No files were successfully scanned")

    invocation: dict[str, object] = {"executionSuccessful": not errors}
    notifications: list[dict[str, Any]] = [
        {
            "descriptor": {"id": "LL_INPUT_ERROR"},
            "level": "error",
            "message": {"text": error},
        }
        for error in sorted(errors)
    ]
    if partial_inspection:
        # Notes can include source-derived names and paths. Emit one fixed
        # warning for the run, separate from failures and lint findings.
        notifications.append({
            "descriptor": {"id": "LL_PARTIAL_INSPECTION"},
            "level": "warning",
            "message": {"text": "Some content could not be inspected. See not_inspected in the JSON report for details."},
        })
    notifications.extend(
        {
            "descriptor": {"id": "LL_SKIPPED_UNPARSEABLE"},
            "level": "warning",
            "message": {"text": f"Skipped a file that could not be parsed. It is {SKIPPED_KINDS}. The content "
                                "was not checked. See skipped in the JSON report for the reason."},
            "locations": [{"physicalLocation": {"artifactLocation": {"uri": uri}}}],
        }
        for uri in sorted(unparsed)
    )
    if notifications:
        invocation["toolExecutionNotifications"] = notifications

    document = {
        "$schema": SARIF_SCHEMA_URI,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "LintLang",
                        "informationUri": "https://github.com/hermes-labs-ai/lintlang",
                        "version": __version__,
                        "semanticVersion": __version__.replace("rc", "-rc."),
                        "rules": [rules[rule_id] for rule_id in sorted(rules)],
                    }
                },
                "invocations": [invocation],
                "results": [item for _, item in sorted(sarif_results, key=lambda pair: pair[0])],
            }
        ],
    }
    return json.dumps(document, ensure_ascii=False, indent=2, sort_keys=False) + "\n"


_TEXT = {"text": re.compile(r".*", re.DOTALL)}
_LEVEL = re.compile(r"error|warning|note")
_VERSION = re.compile(r"[0-9][\w.+-]*")
_LOCATION = {"physicalLocation": {
    "artifactLocation": {"uri": re.compile(r"\S+")}, "region": {"startLine": int, "endLine": int},
}}
# Everything that `format_sarif` can write. Free text occurs in messages only.
_REPORT = {
    "$schema": re.compile(re.escape(SARIF_SCHEMA_URI)),
    "version": re.compile(r"2\.1\.0"),
    "runs": [{
        "tool": {"driver": {
            "name": re.compile("LintLang"), "informationUri": re.compile(r"https://github\.com/[\w-]+/lintlang"),
            "version": _VERSION, "semanticVersion": _VERSION,
            "rules": [{"id": re.compile(r"[A-Z]\d+(?:\.\d+)?"), "shortDescription": _TEXT, "helpUri": re.compile(r"https://\S+")}],
        }},
        "invocations": [{"executionSuccessful": bool, "toolExecutionNotifications": [{
            "descriptor": {"id": re.compile(r"LL_[A-Z_]+")}, "level": _LEVEL, "message": _TEXT, "locations": [_LOCATION],
        }]}],
        "results": [{
            "ruleId": re.compile(r"[A-Z]\d+(?:\.\d+)?"), "level": _LEVEL, "message": _TEXT, "locations": [_LOCATION],
            "relatedLocations": [{"id": int, **_LOCATION}],
        }],
        "properties": {"lintlangBaseline": {"suppressed": int, "verdictScope": re.compile("remaining findings")}},
    }],
}


def _fits(value: object, shape: object) -> bool:
    if isinstance(shape, dict):
        return isinstance(value, dict) and all(key in shape and _fits(item, shape[key]) for key, item in value.items())
    if isinstance(shape, list):
        return isinstance(value, list) and all(_fits(item, shape[0]) for item in value)
    if isinstance(shape, re.Pattern):
        return isinstance(value, str) and shape.fullmatch(value) is not None
    return type(value) is shape


def is_sarif_report(path: Path) -> bool:
    """Whether the whole file is a report that LintLang wrote. Nothing else may be replaced."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        run, = document["runs"]
        complete = {"tool", "invocations", "results"} <= run.keys() and {"name", "informationUri"} <= run["tool"]["driver"].keys()
    except (OSError, ValueError, LookupError, TypeError, AttributeError, RecursionError):
        return False
    return complete and document.keys() == _REPORT.keys() and _fits(document, _REPORT)


def format_sarif_error(message: str) -> str:
    """Return a valid SARIF envelope that unambiguously records a fatal output error."""
    document = json.loads(format_sarif({}, repository_root=Path.cwd()))
    notification = document["runs"][0]["invocations"][0]["toolExecutionNotifications"][0]
    notification["message"]["text"] = message
    return json.dumps(document, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
