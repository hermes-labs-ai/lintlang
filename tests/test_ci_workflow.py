"""Security contracts for the repository CI workflow."""

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
CI_WORKFLOW = yaml.safe_load(
    (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
)
LINTLANG_WORKFLOW = yaml.safe_load(
    (REPO_ROOT / ".github" / "workflows" / "lintlang.yml").read_text(encoding="utf-8")
)
LINTLANG_ADVISORY_WORKFLOW = yaml.safe_load(
    (REPO_ROOT / ".github" / "workflows" / "lintlang-advisory.yml").read_text(encoding="utf-8")
)

CHECKOUT_ACTION = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
LINTLANG_ACTION = "hermes-labs-ai/lintlang@8c624b1cc71d99b57efc92148ac8d3e05209e45c"
UPLOAD_SARIF_ACTION = "github/codeql-action/upload-sarif@cdf488f595d80d6e07e03d4674febd5ab45fa938"


def test_ci_checkout_credentials_are_not_available_to_repository_code():
    checkout_steps = [
        step
        for job in CI_WORKFLOW["jobs"].values()
        for step in job["steps"]
        if step.get("uses", "").startswith("actions/checkout@")
    ]

    assert len(checkout_steps) == 2
    assert all(step.get("with", {}).get("persist-credentials") is False for step in checkout_steps)


def test_lintlang_required_workflow_keeps_the_blocking_and_sarif_contract():
    job = LINTLANG_WORKFLOW["jobs"]["language-contract"]

    assert job["name"] == "language-contract / language-contract"
    assert LINTLANG_WORKFLOW["permissions"] == {
        "contents": "read",
        "security-events": "write",
    }
    checkout, scan, upload = job["steps"]
    assert checkout["uses"] == CHECKOUT_ACTION
    assert checkout["with"]["persist-credentials"] is False
    assert scan["uses"] == LINTLANG_ACTION
    assert scan["with"] == {"path": "AGENTS.md", "fail-on": "fail", "sarif-file": "lintlang.sarif"}
    assert upload["uses"] == UPLOAD_SARIF_ACTION
    assert upload["with"]["sarif_file"] == scan["with"]["sarif-file"]
    assert upload["if"] == (
        "always() && (github.event_name == 'push' || (github.actor != 'dependabot[bot]'"
        " && github.event.pull_request.head.repo.full_name == github.repository))"
    )


def test_lintlang_advisory_workflow_uses_the_release_without_a_finding_threshold():
    workflow = LINTLANG_ADVISORY_WORKFLOW
    checkout, scan = workflow["jobs"]["inspect-instructions"]["steps"]

    assert workflow["permissions"] == {"contents": "read"}
    assert checkout["uses"] == CHECKOUT_ACTION
    assert checkout["with"]["persist-credentials"] is False
    assert scan["name"] == "Scan agent instructions"
    assert scan["uses"] == LINTLANG_ACTION
    assert scan["with"] == {"path": "integrations/copilot-cli/skills/lintlang-audit/SKILL.md"}
    assert (REPO_ROOT / scan["with"]["path"]).is_file()
