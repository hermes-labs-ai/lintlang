"""Security contracts for the repository CI workflow."""

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from tests.shell_helpers import bash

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
LINTLANG_ACTION = "hermes-labs-ai/lintlang@cdc8a88c1fb212a5384728ab0a2f5e4ca74107c9"
UPLOAD_SARIF_ACTION = "github/codeql-action/upload-sarif@cdf488f595d80d6e07e03d4674febd5ab45fa938"
CONSUMER_CHECK = "examples/pre-commit-index/check.py"
CONSUMER_CONFIG = "examples/pre-commit-index/.pre-commit-config.yaml"
GATE_RUNNER = ".hermes/hermes_gate_runner.py"
GATE_POLICY = ".hermes/gate.toml"

# The source distribution omits the Gate files. A Git checkout must have them.
needs_gate_files = pytest.mark.skipif(
    not (REPO_ROOT / ".git").exists(), reason="the source distribution omits the Gate files"
)
needs_gate_runtime = pytest.mark.skipif(
    os.name == "nt" or sys.version_info < (3, 11), reason="the Gate runner needs POSIX and Python 3.11"
)
# A pull request without a base commit gets a name no Git ref can have.
VALIDATOR_REF = (
    "${{ github.event_name == 'pull_request' && (github.event.pull_request.base.sha || 'base commit missing')"
    " || github.sha }}"
)


def test_ci_checkout_credentials_are_not_available_to_repository_code():
    checkout_steps = [
        step
        for job in CI_WORKFLOW["jobs"].values()
        for step in job["steps"]
        if step.get("uses", "").startswith("actions/checkout@")
    ]

    assert len(checkout_steps) == 4
    assert all(step.get("with", {}).get("persist-credentials") is False for step in checkout_steps)


def _validator_steps(name, job, files):
    """Check the token policy and the base checkout. Return the steps and the proposed checkout's index."""
    workflow = yaml.safe_load((REPO_ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))
    # YAML 1.1 reads the bare key `on` as a boolean.
    assert "pull_request" in workflow[True] and "pull_request_target" not in workflow[True]
    assert workflow["permissions"] == {"contents": "read"}
    assert "permissions" not in workflow["jobs"][job]

    steps = workflow["jobs"][job]["steps"]
    assert not any("continue-on-error" in step for step in steps)
    base, proposed = [
        index for index, step in enumerate(steps)
        if step.get("uses") == CHECKOUT_ACTION and "repository" not in step["with"]
    ]
    assert base == 0 and steps[base]["with"]["ref"] == VALIDATOR_REF
    assert set(steps[base]["with"]["sparse-checkout"].split()) == {f"/{file}" for file in files}
    assert "ref" not in steps[proposed]["with"]
    assert all(steps[index]["with"]["persist-credentials"] is False for index in (base, proposed))
    return steps, proposed


def _step_running(steps, command):
    (index,) = [index for index, step in enumerate(steps) if command in step.get("run", "")]
    return index


def test_consumer_check_from_the_base_commit_finishes_before_the_proposed_checkout():
    steps, proposed = _validator_steps("ci.yml", "test", {CONSUMER_CHECK, CONSUMER_CONFIG})
    install = _step_running(steps, "-m pip install --no-cache-dir 'pre-commit")
    check = _step_running(steps, f"python -I -S consumer-check/{CONSUMER_CHECK}")
    assert install < check < proposed < _step_running(steps, "pip install -e")


@needs_gate_files
def test_gate_setup_from_the_base_commit_finishes_before_the_proposed_checkout():
    steps, proposed = _validator_steps("hermes-quality.yml", "full", {GATE_RUNNER, GATE_POLICY, "pyproject.toml"})
    install = _step_running(steps, "-m pip install")
    assert "gate-base/pyproject.toml" in steps[install]["run"]
    assert install < proposed
    (gate,) = steps[proposed + 1:]
    assert f"python3 -I -S ../gate-base/{GATE_RUNNER} full" in gate["run"]


def _run_gate_step(tmp_path, native_status=0):
    """Run the workflow's Gate step on two small trees with different policies."""
    proposed, base = tmp_path / "proposed", tmp_path / "gate-base"
    for root, name in ((proposed, "proposed-policy"), (base, "base-policy")):
        (root / ".hermes").mkdir(parents=True, exist_ok=True)
        if not (root / GATE_POLICY).exists():
            argv = json.dumps([sys.executable, "native.py"])
            policy = f'[[full]]\nname = "{name}"\nargv = {argv}\ntimeout_seconds = 20.0\n'
            (root / GATE_POLICY).write_text(policy, encoding="utf-8")
    (proposed / "src/lintlang").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REPO_ROOT / GATE_RUNNER, base / GATE_RUNNER)
    (proposed / GATE_RUNNER).write_text("print('proposed runner')\n", encoding="utf-8")
    (proposed / "native.py").write_text(
        f"print('native test in the proposed tree')\nraise SystemExit({native_status})\n", encoding="utf-8"
    )
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    subprocess.run(["git", "init", "--quiet", "--template="], cwd=proposed, env=env, check=True)
    workflow = yaml.safe_load((REPO_ROOT / ".github/workflows/hermes-quality.yml").read_text(encoding="utf-8"))
    script = workflow["jobs"]["full"]["steps"][-1]["run"]
    return subprocess.run(
        # GitHub runs an unspecified shell with -e.
        [bash(), "-e", "-c", f"python3() {{ {shlex.quote(sys.executable)} \"$@\"; }}\n" + script],
        cwd=proposed, env=env, check=False, capture_output=True, text=True, encoding="utf-8", timeout=30,
    )


@needs_gate_files
@needs_gate_runtime
@pytest.mark.parametrize(("native_status", "expected"), [(0, "PASS"), (3, "FAIL")])
def test_gate_step_runs_proposed_tests_under_the_base_runner_and_policy(tmp_path, native_status, expected):
    result = _run_gate_step(tmp_path, native_status)
    assert result.returncode == (0 if expected == "PASS" else 1), result.stderr
    report = json.loads(result.stdout)
    assert report["status"] == expected
    (check,) = report["checks"]
    assert (check["name"], check["returncode"]) == ("base-policy", native_status)
    assert check["stdout"] == "native test in the proposed tree\n"


@needs_gate_files
@needs_gate_runtime
def test_gate_step_stops_when_the_base_policy_has_no_regular_file_to_replace(tmp_path):
    (tmp_path / "proposed" / GATE_POLICY).mkdir(parents=True)
    result = _run_gate_step(tmp_path)
    assert result.returncode == 1
    assert result.stdout.startswith("::error::The base Gate policy needs")
    assert "native test" not in result.stdout


@pytest.mark.skipif(os.name == "nt", reason="the stand-in pre-commit command is a POSIX script")
@pytest.mark.parametrize("reports_conflict", [True, False])
def test_consumer_check_reads_its_sibling_config_and_requires_the_conflict(tmp_path, reports_conflict):
    base, proposed, tools = (tmp_path / name for name in ("base", "proposed", "bin"))
    for root in (base, proposed):
        (root / CONSUMER_CHECK).parent.mkdir(parents=True)
    for file in (CONSUMER_CHECK, CONSUMER_CONFIG):
        shutil.copyfile(REPO_ROOT / file, base / file)
    (proposed / CONSUMER_CONFIG).write_text("repos: []\n", encoding="utf-8")

    # Stand in for the network install. The hosted step runs the pinned hook.
    used = tmp_path / "used-config.yaml"
    tools.mkdir()
    hook = tmp_path / "hook.py"
    hook.write_text(f"""import pathlib, subprocess, sys
pathlib.Path({str(used)!r}).write_bytes(pathlib.Path(".pre-commit-config.yaml").read_bytes())
staged = subprocess.run(["git", "show", ":CLAUDE.md"], capture_output=True, check=True).stdout
if {reports_conflict} and staged.startswith(b"Never"):
    print("O1: Cross-file Instruction Conflict")
    sys.exit(1)
print("AGENTS.md CLAUDE.md")
""", encoding="utf-8")
    command = tools / "pre-commit"
    command.write_text(f"#!/bin/sh\nexec {shlex.join([sys.executable, str(hook)])}\n", encoding="utf-8")
    command.chmod(0o755)

    result = subprocess.run(
        [sys.executable, "-I", "-S", str(base / CONSUMER_CHECK)], cwd=proposed,
        env={**os.environ, "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"},
        check=False, capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert (result.returncode == 0) is reports_conflict, result.stderr
    assert used.read_bytes() == (REPO_ROOT / CONSUMER_CONFIG).read_bytes()
    assert ("Expected the staged conflict to block with O1." in result.stderr) is not reports_conflict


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
    checkout, scan, summary = workflow["jobs"]["inspect-instructions"]["steps"]

    assert workflow["permissions"] == {"contents": "read"}
    assert checkout["uses"] == CHECKOUT_ACTION
    assert checkout["with"]["persist-credentials"] is False
    assert scan["name"] == "Scan agent instructions"
    assert scan["id"] == "scan"
    assert scan["uses"] == LINTLANG_ACTION
    assert scan["with"] == {
        "path": "integrations/copilot-cli/skills/lintlang-audit/SKILL.md",
        "sarif-file": "${{ runner.temp }}/lintlang-advisory.sarif",
    }
    assert (REPO_ROOT / scan["with"]["path"]).is_file()
    assert summary["if"] == "${{ !cancelled() }}"
    assert summary["env"] == {
        "SCAN_OUTCOME": "${{ steps.scan.outcome }}",
        "SCAN_REPORT": scan["with"]["sarif-file"],
    }
    assert summary["shell"] == "bash"


def _run_advisory_summary(tmp_path, outcome, results=None):
    report = tmp_path / "report.sarif"
    summary = tmp_path / "summary.md"
    if results is not None:
        run = {"invocations": [{"executionSuccessful": True}], "results": results}
        report.write_text(json.dumps({"runs": [run]}), encoding="utf-8")
    script = LINTLANG_ADVISORY_WORKFLOW["jobs"]["inspect-instructions"]["steps"][-1]["run"]
    result = subprocess.run(
        [bash(), "-c", f"python3() {{ {shlex.quote(Path(sys.executable).as_posix())} \"$@\"; }}\n" + script],
        env=dict(os.environ, PYTHONUTF8="1", SCAN_OUTCOME=outcome, SCAN_REPORT=str(report), GITHUB_STEP_SUMMARY=str(summary)),
        check=False,
        capture_output=True,
        text=True, encoding="utf-8",
        timeout=10,
    )
    return result, summary.read_text(encoding="utf-8") if summary.is_file() else ""


def test_advisory_summary_lists_codes_and_lines_without_source_text(tmp_path):
    finding = {
        "ruleId": "H1.1",
        "message": {"text": "Fixture tool description"},
        "locations": [{"physicalLocation": {"region": {"startLine": 7}}}],
    }
    result, summary = _run_advisory_summary(tmp_path, "success", [finding] * 21)
    assert result.returncode == 0, result.stderr
    assert "Structural findings: **21**" in summary
    assert summary.count("- `H1.1` at line 7") == 20
    assert "Showing the first 20 findings." in summary
    assert "Fixture tool description" not in summary
    begin, *details, end, notice = result.stdout.splitlines()
    assert begin.startswith("::stop-commands::")
    token = begin.removeprefix("::stop-commands::")
    assert len(token) == 32
    assert end == f"::{token}::"
    assert details.count("H1.1 — Fixture tool description") == 21
    assert notice.startswith("::notice title=LintLang advisory scan::Structural findings: 21.")
    assert notice.count("H1.1 at line 7") == 4
    assert "Fixture tool description" not in notice


def test_advisory_summary_distinguishes_clean_output_from_a_failed_scan(tmp_path):
    result, summary = _run_advisory_summary(tmp_path, "failure")
    assert result.returncode == 0, result.stderr
    assert "The scan did not complete" in summary
    assert "Structural findings" not in summary
    assert result.stdout.startswith("::notice title=LintLang advisory scan::The scan did not complete.")

    (tmp_path / "summary.md").unlink()
    result, summary = _run_advisory_summary(tmp_path, "success", [])
    assert result.returncode == 0, result.stderr
    assert "Structural findings: **0**" in summary
    assert result.stdout.strip() == "::notice title=LintLang advisory scan::Structural findings: 0."


def test_precision_input_is_pinned_and_read_only_after_repository_tests():
    from tests.test_differentia_corpus import CORPUS_ENV, MARKETPLACE_REVISION

    steps = CI_WORKFLOW["jobs"]["test"]["steps"]
    checkout, check = steps[-2:]
    assert checkout["uses"] == CHECKOUT_ACTION
    assert checkout["with"] == {
        "repository": "anthropics/claude-plugins-official",
        "ref": MARKETPLACE_REVISION,
        "path": ".precision-input",
        "persist-credentials": False,
    }
    assert checkout["if"] == check["if"] == "matrix.python-version == '3.12'"
    assert "3.12" in CI_WORKFLOW["jobs"]["test"]["strategy"]["matrix"]["python-version"]
    assert check["env"] == {CORPUS_ENV: checkout["with"]["path"]}
    assert check["run"] == "python -m pytest -q tests/test_differentia_corpus.py"


@needs_gate_files
@needs_gate_runtime
@pytest.mark.parametrize("peer", ["sibling", ".hidden", "link", "package-link", "src-link"])
def test_gate_requires_the_declared_source_layout(tmp_path, peer):
    src = tmp_path / "proposed/src"
    package = src / "lintlang"
    if peer == "src-link":
        src.parent.mkdir()
        src.symlink_to(tmp_path / "other", target_is_directory=True)
        (tmp_path / "other").mkdir()
    elif peer == "package-link":
        src.mkdir(parents=True)
        (tmp_path / "other").mkdir()
        package.symlink_to(tmp_path / "other", target_is_directory=True)
    elif peer == "link":
        src.mkdir(parents=True)
        (src / peer).symlink_to(tmp_path / "missing")
    else:
        src.mkdir(parents=True)
        (src / peer).touch()
    result = _run_gate_step(tmp_path)
    assert result.returncode == 1
    assert "expected only the lintlang package" in result.stderr
    assert "native test" not in result.stdout


@needs_gate_files
@needs_gate_runtime
def test_gate_native_python_uses_installed_pytest(tmp_path):
    policy = tmp_path / "gate-base" / GATE_POLICY
    policy.parent.mkdir(parents=True)
    argv = [sys.executable, "-c", "import sys; sys.path.insert(0, 'src'); import pytest; "
            "print(sys.flags.safe_path, pytest.__file__)"]
    policy.write_text(f'[[full]]\nname = "origin"\nargv = {json.dumps(argv)}\n', encoding="utf-8")
    result = _run_gate_step(tmp_path)
    assert result.returncode == 0, result.stderr
    (check,) = json.loads(result.stdout)["checks"]
    assert check["stdout"].strip() == f"True {pytest.__file__}"
