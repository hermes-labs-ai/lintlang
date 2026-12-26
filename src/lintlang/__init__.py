"""lintlang — Linguistic linter for AI agent systems.

Catches vague tool descriptions, missing constraints, schema mismatches,
and other language-level failures in AI agent configurations.

Quick start::

    from lintlang import scan_file, compute_verdict

    result = scan_file("config.yaml")
    verdict = compute_verdict(result)
    print(f"Verdict: {verdict}")  # ERROR, SKIPPED, PASS, REVIEW, or FAIL
    for f in result.structural_findings:
        print(f"  [{f.severity.value}] {f.description}")
"""

__version__ = "1.0.0rc1"

from lintlang.herm import HermResult, score_text
from lintlang.patterns import AgentConfig, Finding, Severity
from lintlang.preflight import (
    ConstraintKind,
    ContextBinding,
    ContextConstraint,
    ContextContract,
    ContextRequirement,
    ContextSource,
    Correction,
    CorrectionError,
    Delivery,
    Override,
    PreflightPolicy,
    PreflightRequest,
    PreflightResult,
    apply_correction,
    preflight_text,
)
from lintlang.preflight import (
    Status as PreflightStatus,
)
from lintlang.report import compute_verdict
from lintlang.scanner import ScanResult, scan_config, scan_directory, scan_file, scan_python_file

__all__ = [
    "__version__",
    "scan_file",
    "scan_python_file",
    "scan_directory",
    "scan_config",
    "compute_verdict",
    "ScanResult",
    "HermResult",
    "AgentConfig",
    "Finding",
    "Severity",
    "score_text",
    "ConstraintKind",
    "ContextBinding",
    "ContextConstraint",
    "ContextContract",
    "ContextRequirement",
    "ContextSource",
    "Correction",
    "CorrectionError",
    "Delivery",
    "Override",
    "PreflightPolicy",
    "PreflightRequest",
    "PreflightResult",
    "PreflightStatus",
    "apply_correction",
    "preflight_text",
]
