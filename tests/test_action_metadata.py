"""Contract tests for the first-party composite GitHub Action."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import venv
from pathlib import Path

import pytest
import yaml

from tests.shell_helpers import bash

REPO_ROOT = Path(__file__).resolve().parent.parent
ACTION = yaml.safe_load((REPO_ROOT / "action.yml").read_text(encoding="utf-8"))


def _scan_python(tmp_path: Path) -> Path:
    # These scan-step tests run the actual CLI from the source tree even when
    # pytest was launched without an installed package. CI smoke tests install it.
    command = tmp_path / "action python"
    command.write_text(
        f'#!/usr/bin/env bash\n[ "$1" = "-I" ] || exit 2\nshift\nexec {shlex.quote(Path(sys.executable).as_posix())} "$@"\n',
        encoding="utf-8", newline="\n",
    )
    command.chmod(0o755)
    return command


def _action_env(tmp_path: Path, source: Path | str, baseline: Path | None = None, **extra: str) -> dict[str, str]:
    return {
        **os.environ,
        "LINTLANG_PYTHON": _scan_python(tmp_path).as_posix(),
        "PYTHONPATH": str(REPO_ROOT / "src"),
        "LINTLANG_PATH": str(source),
        "LINTLANG_PATHS": "",
        "LINTLANG_WORKSPACE_ROOTS": "",
        "LINTLANG_ALSO_DISCOVER": "",
        "LINTLANG_EXCLUDE": "",
        "LINTLANG_MIN_SEVERITY": "",
        "LINTLANG_SARIF_FILE": str(tmp_path / "report.sarif"),
        "LINTLANG_JOB_SUMMARY": "true",
        "GITHUB_STEP_SUMMARY": str(tmp_path / "job-summary.md"),
        "LINTLANG_FAIL_ON": "fail",
        "LINTLANG_ORCHESTRATION": "false",
        "LINTLANG_REPEATED_DIRECTIVES": "false",
        "LINTLANG_PRIORITY_CLAIMS": "false",
        "LINTLANG_REQUIRED_DIRECTIVES": "",
        "LINTLANG_BASELINE": str(baseline) if baseline is not None else "",
        **extra,
    }


def _run_action(output_format: str, tmp_path: Path, env: dict[str, str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    scan = ACTION["runs"]["steps"][2]
    if output_format == "terminal":
        env = {**env, "LINTLANG_SARIF_FILE": ""}
    return subprocess.run(
        [bash(), "-e", "-o", "pipefail", "-c", scan["run"]],
        cwd=tmp_path if cwd is None else cwd,
        env=env,
        text=True, encoding="utf-8",
        capture_output=True,
        check=False,
    )


def _create_baseline(source: Path, baseline: Path, tmp_path: Path) -> bytes:
    completed = subprocess.run(
        [sys.executable, "-m", "lintlang", "scan", str(source), "--write-baseline", str(baseline)],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")},
        text=True, encoding="utf-8",
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    return baseline.read_bytes()


def test_marketplace_metadata_and_inputs_are_minimal():
    assert ACTION["name"] == "LintLang Agent Config Linter"
    assert ACTION["description"]
    assert ACTION["branding"] == {"icon": "check-circle", "color": "blue"}
    assert ACTION["runs"]["using"] == "composite"
    assert ACTION.get("outputs") is None

    inputs = ACTION["inputs"]
    assert set(inputs) == {
        "path", "paths", "workspace-roots", "also-discover", "exclude", "min-severity", "fail-on",
        "orchestration", "repeated-directives",
        "priority-claims", "required-directives", "baseline", "python-version", "sarif-file", "job-summary",
    }
    for name in ("path", "paths", "workspace-roots", "also-discover", "exclude", "min-severity", "required-directives"):
        assert inputs[name]["required"] is False
        assert inputs[name]["default"] == ""
    assert inputs["fail-on"]["default"] == ""
    for name in ("orchestration", "repeated-directives", "priority-claims"):
        assert inputs[name]["required"] is False
        assert inputs[name]["default"] == "false"
    assert inputs["baseline"]["required"] is False
    assert inputs["baseline"]["default"] == ""
    assert inputs["python-version"]["default"] == "3.12"
    assert inputs["job-summary"]["required"] is False
    assert inputs["job-summary"]["default"] == "true"
    assert inputs["sarif-file"]["required"] is False
    assert inputs["sarif-file"]["default"] == ""


def test_setup_python_is_pinned_to_a_full_commit_sha():
    setup = ACTION["runs"]["steps"][0]
    owner_repo, sha = setup["uses"].split("@", maxsplit=1)
    assert owner_repo == "actions/setup-python"
    assert re.fullmatch(r"[0-9a-f]{40}", sha)
    assert setup["with"]["python-version"] == "${{ inputs.python-version }}"


def test_selected_action_ref_is_installed_and_inputs_are_not_shell_interpolated():
    install, scan = ACTION["runs"]["steps"][1:]
    assert install["id"] == "install"
    assert 'dir=os.environ["RUNNER_TEMP"]' in install["run"]
    assert 'venv.create(directory, with_pip=True, symlinks=os.name != "nt")' in install["run"]
    assert 'pip = [executable, "-I", "-X", "utf8", "-m", "pip"]' in install["run"]
    assert '[*pip, "install", os.environ["GITHUB_ACTION_PATH"]]' in install["run"]
    assert 'install_env["PIP_CONFIG_FILE"] = os.devnull' in install["run"]
    assert 'print(f"python={executable.as_posix()}", file=output)' in install["run"]
    assert "GITHUB_PATH" not in install["run"]
    assert scan["env"] == {
        "LINTLANG_PYTHON": "${{ steps.install.outputs.python }}",
        "LINTLANG_PATH": "${{ inputs.path }}",
        "LINTLANG_PATHS": "${{ inputs.paths }}",
        "LINTLANG_WORKSPACE_ROOTS": "${{ inputs.workspace-roots }}",
        "LINTLANG_ALSO_DISCOVER": "${{ inputs.also-discover }}",
        "LINTLANG_EXCLUDE": "${{ inputs.exclude }}",
        "LINTLANG_MIN_SEVERITY": "${{ inputs.min-severity }}",
        "LINTLANG_FAIL_ON": "${{ inputs.fail-on }}",
        "LINTLANG_ORCHESTRATION": "${{ inputs.orchestration }}",
        "LINTLANG_REPEATED_DIRECTIVES": "${{ inputs.repeated-directives }}",
        "LINTLANG_PRIORITY_CLAIMS": "${{ inputs.priority-claims }}",
        "LINTLANG_REQUIRED_DIRECTIVES": "${{ inputs.required-directives }}",
        "LINTLANG_BASELINE": "${{ inputs.baseline }}",
        "LINTLANG_SARIF_FILE": "${{ inputs.sarif-file }}",
        "LINTLANG_JOB_SUMMARY": "${{ inputs.job-summary }}",
    }
    assert '"$LINTLANG_PYTHON" -I -X utf8 -' in scan["run"]
    assert "from lintlang.cli import main" in scan["run"]
    assert "--write-baseline" not in scan["run"]
    assert "${{" not in install["run"]
    assert "${{" not in scan["run"]


@pytest.mark.parametrize(
    ("site_settings", "safety_env", "expected"),
    [
        (
            "no-index = true\nfind-links = local-wheels",
            {"PIP_INDEX_URL": "http://127.0.0.1:1/simple"},
            "PIP_NO_INDEX, PIP_FIND_LINKS",
        ),
        ("pypi-url = http://127.0.0.1:1/local-wheels", {"PIP_NO_INDEX": "1"}, "PIP_INDEX_URL"),
    ],
)
def test_install_reports_site_package_settings_before_creating_a_venv(tmp_path, site_settings, safety_env, expected):
    selected_python = tmp_path / "selected Python"
    venv.create(selected_python, symlinks=os.name != "nt")
    config = selected_python / ("pip.ini" if os.name == "nt" else "pip.conf")
    original = f"[global]\n{site_settings}\n"
    config.write_text(original, encoding="utf-8")
    runner_temp = tmp_path / "runner temp"
    runner_temp.mkdir()
    python_bin = selected_python / ("Scripts" if os.name == "nt" else "bin")
    env = {name: value for name, value in os.environ.items() if not name.startswith("PIP_")}
    env.update({
        "PATH": f"{python_bin}{os.pathsep}{env['PATH']}",
        "RUNNER_TEMP": str(runner_temp),
        "GITHUB_ACTION_PATH": str(REPO_ROOT),
        "GITHUB_OUTPUT": str(tmp_path / "output"),
        "PIP_RETRIES": "0",
        **safety_env,
    })

    completed = subprocess.run(
        [bash(), "-e", "-o", "pipefail", "-c", ACTION["runs"]["steps"][1]["run"]],
        cwd=tmp_path, env=env, text=True, encoding="utf-8", capture_output=True, check=False,
    )

    assert completed.returncode == 1
    assert "pip site configuration" in completed.stderr
    assert expected in completed.stderr
    assert "local-wheels" not in completed.stderr
    assert not list(runner_temp.iterdir())
    assert not (tmp_path / "output").exists()
    assert config.read_text(encoding="utf-8") == original


def test_explicit_fail_on_blocks_failing_fixture(tmp_path):
    outcomes = []
    for fixture in ("clean_config.yaml", "bad_tool_descriptions.yaml"):
        env = _action_env(tmp_path, f"samples/{fixture}")
        completed = _run_action("terminal", tmp_path, env, cwd=REPO_ROOT)
        outcomes.append(completed.returncode)

    assert outcomes == [0, 1]


def _write_review_only_fixture(tmp_path: Path) -> Path:
    """A skill whose only finding is MEDIUM H1.9 (name/directory mismatch)."""
    skill_dir = tmp_path / "skills" / "wrong-dir"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        "name: right-name\n"
        "description: A skill that does the thing when the user asks for the thing to be done properly.\n"
        "---\n"
        "\n"
        "# Right Name\n"
        "\n"
        "Do the thing.\n",
        encoding="utf-8",
    )
    return tmp_path


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
@pytest.mark.parametrize(
    ("fail_on", "fixture", "expected"),
    [
        # Advisory default: empty input never fails on verdicts.
        ("", "bad", 0),
        ("", "review-only", 0),
        # Whitespace-only input trims to empty: still advisory, exit 0.
        (" ", "bad", 0),
        ("\t", "bad", 0),
        (" \t\n ", "bad", 0),
        # 'fail' blocks only on FAIL verdicts.
        ("fail", "bad", 1),
        ("fail", "review-only", 0),
        (" \tfail\n ", "bad", 1),
        # 'review' blocks on FAIL or REVIEW verdicts.
        ("review", "bad", 1),
        ("review", "review-only", 1),
        (" \treview\n ", "review-only", 1),
    ],
)
def test_fail_on_thresholds(tmp_path, output_format, fail_on, fixture, expected):
    if fixture == "bad":
        # Keep the scan inside the repo so SARIF source-root checks pass.
        source = "samples/bad_tool_descriptions.yaml"
        cwd = REPO_ROOT
    else:
        source = str(_write_review_only_fixture(tmp_path))
        cwd = tmp_path
    env = _action_env(tmp_path, source, LINTLANG_FAIL_ON=fail_on, LINTLANG_SARIF_FILE=str(tmp_path / "report.sarif"))
    completed = _run_action(output_format, tmp_path, env, cwd=cwd)
    assert completed.returncode == expected, completed.stdout + completed.stderr
    if output_format == "sarif":
        # The report is written even when the verdict is advisory or blocking.
        document = json.loads((tmp_path / "report.sarif").read_text(encoding="utf-8"))
        assert document["version"] == "2.1.0"
        assert document["runs"][0]["results"]


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
@pytest.mark.parametrize("fail_on", ["f ail", "re\tview", "fail review", "invalid"])
def test_action_rejects_malformed_fail_on(tmp_path, output_format, fail_on):
    source = tmp_path / "agent.yaml"
    source.write_text("system_prompt: Be concise.\n", encoding="utf-8")
    env = _action_env(
        tmp_path,
        source,
        LINTLANG_FAIL_ON=fail_on,
        LINTLANG_SARIF_FILE=str(tmp_path / "report.sarif"),
    )

    completed = _run_action(output_format, tmp_path, env)

    assert completed.returncode == 2
    assert "invalid choice" in completed.stderr


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
@pytest.mark.parametrize("input_state", ["missing", "malformed"])
def test_advisory_action_preserves_input_errors(tmp_path, output_format, input_state):
    source = tmp_path / "agent.yaml"
    if input_state == "malformed":
        source.write_text("tools: [\n", encoding="utf-8")
    env = _action_env(
        tmp_path,
        source,
        LINTLANG_FAIL_ON="",
        LINTLANG_SARIF_FILE=str(tmp_path / "report.sarif"),
    )

    completed = _run_action(output_format, tmp_path, env)

    assert completed.returncode == 1
    if output_format == "sarif":
        document = json.loads((tmp_path / "report.sarif").read_text(encoding="utf-8"))
        assert document["runs"][0]["invocations"][0]["executionSuccessful"] is False


def test_sarif_step_writes_real_report_before_preserving_failing_verdict(tmp_path):
    report = tmp_path / "nested" / "lintlang.sarif"
    env = _action_env(
        tmp_path, "samples/bad_tool_descriptions.yaml", LINTLANG_SARIF_FILE=str(report)
    )
    completed = _run_action("sarif", tmp_path, env, cwd=REPO_ROOT)

    assert completed.returncode == 1
    document = json.loads(report.read_text(encoding="utf-8"))
    assert document["version"] == "2.1.0"
    assert document["runs"][0]["results"]


def test_sarif_step_rejects_output_that_is_the_input_without_overwriting_it(tmp_path):
    source = tmp_path / "agent.yaml"
    original = "system_prompt: Be concise.\n"
    source.write_text(original, encoding="utf-8")
    env = _action_env(tmp_path, source, LINTLANG_SARIF_FILE=str(source))

    completed = _run_action("sarif", tmp_path, env)

    assert completed.returncode != 0
    assert source.read_text(encoding="utf-8") == original
    assert "must differ" in completed.stderr


def test_sarif_step_rejects_an_existing_directory_as_the_output(tmp_path):
    source = tmp_path / "agent.yaml"
    source.write_text("system_prompt: Be concise.\n", encoding="utf-8")
    report_directory = tmp_path / "reports"
    report_directory.mkdir()
    env = _action_env(tmp_path, source, LINTLANG_SARIF_FILE=str(report_directory))

    completed = _run_action("sarif", tmp_path, env)

    assert completed.returncode != 0
    assert list(report_directory.iterdir()) == []
    assert "must name a file" in completed.stderr


def test_sarif_step_does_not_add_its_output_to_a_directory_scan(tmp_path):
    scan_root = tmp_path / "configs"
    scan_root.mkdir()
    (scan_root / "agent.yaml").write_text("system_prompt: Be concise.\n", encoding="utf-8")
    report = scan_root / "lintlang.sarif.json"
    env = _action_env(tmp_path, scan_root, LINTLANG_SARIF_FILE=str(report))

    completed = _run_action("sarif", tmp_path, env)

    assert completed.returncode == 0, completed.stderr
    document = json.loads(report.read_text(encoding="utf-8"))
    assert document["runs"][0]["invocations"][0]["executionSuccessful"] is True


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
@pytest.mark.parametrize("fail_on", ["fail", "review"])
def test_action_baseline_passes_known_findings_and_fails_new_findings(tmp_path, output_format, fail_on):
    scan_root = tmp_path / "configs"
    scan_root.mkdir()
    source = scan_root / "agent.yaml"
    original = (REPO_ROOT / "samples" / "bad_tool_descriptions.yaml").read_bytes()
    source.write_bytes(original)
    baseline = tmp_path / "baseline.json"
    baseline_bytes = _create_baseline(scan_root, baseline, tmp_path)
    report = tmp_path / "report.sarif"
    env = _action_env(
        tmp_path,
        scan_root,
        baseline,
        LINTLANG_FAIL_ON=fail_on,
        LINTLANG_SARIF_FILE=str(report),
    )

    known = _run_action(output_format, tmp_path, env)

    assert known.returncode == 0, known.stdout + known.stderr
    if output_format == "sarif":
        assert json.loads(report.read_text(encoding="utf-8"))["runs"][0]["results"] == []

    new_source = scan_root / "new-agent.yaml"
    new_source.write_bytes(original)
    new = _run_action(output_format, tmp_path, env)

    assert new.returncode == 1, new.stdout + new.stderr
    if output_format == "sarif":
        assert json.loads(report.read_text(encoding="utf-8"))["runs"][0]["results"]
    assert baseline.read_bytes() == baseline_bytes
    assert source.read_bytes() == original
    assert new_source.read_bytes() == original


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
@pytest.mark.parametrize("baseline_state", ["missing", "invalid"])
@pytest.mark.parametrize("fail_on", ["", "fail"])
def test_action_rejects_missing_or_invalid_baseline_without_creating_or_changing_it(
    tmp_path, output_format, baseline_state, fail_on
):
    source = tmp_path / "agent.yaml"
    original = b"system_prompt: Be concise.\n"
    source.write_bytes(original)
    baseline = tmp_path / "baseline.json"
    invalid_bytes = b'{"not": "a lintlang baseline"}\n'
    if baseline_state == "invalid":
        baseline.write_bytes(invalid_bytes)
    env = _action_env(
        tmp_path,
        source,
        baseline,
        LINTLANG_FAIL_ON=fail_on,
        LINTLANG_SARIF_FILE=str(tmp_path / "report.sarif"),
    )

    completed = _run_action(output_format, tmp_path, env)

    assert completed.returncode != 0
    assert source.read_bytes() == original
    if baseline_state == "missing":
        assert not baseline.exists()
    else:
        assert baseline.read_bytes() == invalid_bytes


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
def test_action_baseline_does_not_hide_input_errors(tmp_path, output_format):
    source = tmp_path / "agent.yaml"
    source.write_bytes((REPO_ROOT / "samples" / "bad_tool_descriptions.yaml").read_bytes())
    baseline = tmp_path / "baseline.json"
    baseline_bytes = _create_baseline(source, baseline, tmp_path)
    invalid_bytes = b"tools: [\n"
    source.write_bytes(invalid_bytes)
    env = _action_env(tmp_path, source, baseline, LINTLANG_SARIF_FILE=str(tmp_path / "report.sarif"))

    completed = _run_action(output_format, tmp_path, env)

    assert completed.returncode != 0
    assert baseline.read_bytes() == baseline_bytes
    assert source.read_bytes() == invalid_bytes


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
def test_action_baseline_path_with_shell_metacharacters_is_inert(tmp_path, output_format):
    source = tmp_path / "agent.yaml"
    original = (REPO_ROOT / "samples" / "bad_tool_descriptions.yaml").read_bytes()
    source.write_bytes(original)
    baseline = tmp_path / "known findings; touch BASELINE_EXECUTED; $(touch BASELINE_SUBSTITUTED).json"
    baseline_bytes = _create_baseline(source, baseline, tmp_path)
    env = _action_env(tmp_path, source, baseline, LINTLANG_SARIF_FILE=str(tmp_path / "report.sarif"))

    completed = _run_action(output_format, tmp_path, env)

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert not (tmp_path / "BASELINE_EXECUTED").exists()
    assert not (tmp_path / "BASELINE_SUBSTITUTED").exists()
    assert baseline.read_bytes() == baseline_bytes
    assert source.read_bytes() == original


@pytest.mark.parametrize("alias", ["same-path", "relative-path", "report-symlink", "baseline-symlink"])
def test_sarif_step_rejects_baseline_output_collision_before_scanning(tmp_path, alias):
    source = tmp_path / "agent.yaml"
    original = (REPO_ROOT / "samples" / "bad_tool_descriptions.yaml").read_bytes()
    source.write_bytes(original)
    baseline = tmp_path / "baseline.json"
    baseline_bytes = _create_baseline(source, baseline, tmp_path)
    report = baseline
    if alias == "relative-path":
        (tmp_path / "nested").mkdir()
        report = Path("nested/../baseline.json")
    elif alias == "report-symlink":
        report = tmp_path / "report.sarif"
        report.symlink_to(baseline)
    elif alias == "baseline-symlink":
        baseline = tmp_path / "baseline-link.json"
        baseline.symlink_to(report)
    env = _action_env(tmp_path, source, baseline, LINTLANG_SARIF_FILE=str(report))
    # An unavailable staging directory must not mask a pre-scan collision.
    env["RUNNER_TEMP"] = str(tmp_path / "nonexistent")
    completed = _run_action("sarif", tmp_path, env)

    assert completed.returncode != 0
    assert "inputs baseline and sarif-file must differ" in completed.stderr
    assert baseline.read_bytes() == baseline_bytes
    assert (tmp_path / "baseline.json").read_bytes() == baseline_bytes
    assert source.read_bytes() == original
    if alias == "report-symlink":
        assert report.is_symlink()
    elif alias == "baseline-symlink":
        assert baseline.is_symlink()


def _multi_env(tmp_path: Path, paths: str, source: str = "", **extra: str) -> dict[str, str]:
    settings = {"LINTLANG_MIN_SEVERITY": "", "LINTLANG_SARIF_FILE": str(tmp_path / "report.sarif"), **extra}
    return _action_env(tmp_path, source, LINTLANG_PATHS=paths, **settings)


def _write_root(tmp_path: Path, root: str, sample: str = "clean_config.yaml") -> Path:
    target = tmp_path / root / "agent.yaml"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes((REPO_ROOT / "samples" / sample).read_bytes())
    return target


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
def test_action_scans_all_paths_and_applies_min_severity(tmp_path, output_format):
    roots = ["agents", ".claude/agents", "skills", ".claude/skills"]
    for root in roots:
        _write_root(tmp_path, root)
    _write_review_only_fixture(tmp_path)
    _write_root(tmp_path, roots[-1], "bad_tool_descriptions.yaml")
    env = _multi_env(tmp_path, "\n".join(roots) + "\n", LINTLANG_MIN_SEVERITY="high")

    blocked = _run_action(output_format, tmp_path, env)
    assert blocked.returncode == 1, blocked.stdout + blocked.stderr

    _write_root(tmp_path, roots[-1])
    env["LINTLANG_FAIL_ON"] = "review"
    filtered = _run_action(output_format, tmp_path, env)
    assert filtered.returncode == 0, filtered.stdout + filtered.stderr
    env["LINTLANG_MIN_SEVERITY"] = "medium"
    assert _run_action(output_format, tmp_path, env).returncode == 1


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
@pytest.mark.parametrize(("source", "paths", "roots"), [
    ("", "", ""), ("agents", "agents\n", ""), ("agents", "", "team"), ("", "agents", "team"),
    ("agents", "agents", "team"),
])
def test_action_requires_exactly_one_input_mode(tmp_path, output_format, source, paths, roots):
    _write_root(tmp_path, "agents")
    _write_root(tmp_path, "team")
    env = _multi_env(tmp_path, paths, source, LINTLANG_WORKSPACE_ROOTS=roots)
    report = tmp_path / "report.sarif"
    report.write_bytes(b"prior report")

    completed = _run_action(output_format, tmp_path, env)

    assert completed.returncode != 0
    assert "path" in completed.stderr.lower()
    assert report.read_bytes() == b"prior report"


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
@pytest.mark.parametrize(("fail_on", "status"), [("", 0), ("review", 1)])
def test_action_keeps_workspace_requirements_and_opposites_local(tmp_path, output_format, fail_on, status):
    base = "samples/fixtures/independent-roots"
    roots = f"{base}/letters\r\n  \r\n{base}/parcels\r\n"
    env = _multi_env(
        tmp_path, "", LINTLANG_WORKSPACE_ROOTS=roots, LINTLANG_ALSO_DISCOVER="SOUL.md\r\n\r\nTOOLS.md\r\n",
        LINTLANG_ORCHESTRATION="true", LINTLANG_REQUIRED_DIRECTIVES="Always report delivery errors to support.",
        LINTLANG_FAIL_ON=fail_on,
    )
    independent = _run_action(output_format, tmp_path, env, cwd=REPO_ROOT)
    assert independent.returncode == status, independent.stdout + independent.stderr
    if output_format == "terminal":
        detail = independent.stdout.partition("SUMMARY")[0].replace("\\", "/")
        assert detail.count("O4:") == 1 and "O1:" not in detail
        assert "letters/SOUL.md" in detail and "parcels/" not in detail
    else:
        report = json.loads((tmp_path / "report.sarif").read_text(encoding="utf-8"))
        [finding] = report["runs"][0]["results"]
        assert finding["ruleId"] == "O4"
        [location] = finding["locations"]
        assert location["physicalLocation"] == {"artifactLocation": {"uri": f"{base}/letters/SOUL.md"}}

    env.update(LINTLANG_PATHS=roots, LINTLANG_WORKSPACE_ROOTS="", LINTLANG_ALSO_DISCOVER="")
    pooled = _run_action(output_format, tmp_path, env, cwd=REPO_ROOT)
    assert pooled.returncode == status, pooled.stdout + pooled.stderr
    assert _o1_count(output_format, tmp_path, pooled) == 1


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
def test_action_workspace_roots_and_extra_names_are_literal(tmp_path, output_format):
    for root in ("--help", "team rules"):
        (tmp_path / root).mkdir()
        (tmp_path / root / "--review.md").write_text("Always verify the output.\n", encoding="utf-8")
    env = _action_env(
        tmp_path, "", LINTLANG_WORKSPACE_ROOTS="--help\nteam rules", LINTLANG_ALSO_DISCOVER="--review.md",
        LINTLANG_REQUIRED_DIRECTIVES="Always verify the output.", LINTLANG_FAIL_ON="review",
    )
    completed = _run_action(output_format, tmp_path, env)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    if output_format == "terminal":
        assert completed.stdout.count("--review.md") >= 2
    else:
        report = json.loads((tmp_path / "report.sarif").read_text(encoding="utf-8"))
        assert report["runs"][0]["invocations"][0]["executionSuccessful"]
        assert not report["runs"][0]["results"]


@pytest.mark.parametrize(("source", "paths", "roots", "names"), [
    ("agents", "", "", "TOOLS.md"), ("", "agents", "", "TOOLS.md"),
    ("agents", "", " \r\n\t", ""), ("", "", " \r\n\t", ""), ("", "", "agents", " \r\n\t"),
    ("", "", "agents", "TOOLS.md\n*.md"), ("", "", "agents\nagents/sub", ""),
])
def test_action_invalid_workspace_options_preserve_prior_sarif(tmp_path, source, paths, roots, names):
    _write_pair(tmp_path / "agents")
    _write_pair(tmp_path / "agents/sub")
    env = _multi_env(tmp_path, paths, source, LINTLANG_WORKSPACE_ROOTS=roots, LINTLANG_ALSO_DISCOVER=names)
    report = tmp_path / "report.sarif"
    report.write_bytes(b"prior report")
    completed = _run_action("sarif", tmp_path, env)
    assert completed.returncode != 0
    assert report.read_bytes() == b"prior report"


@pytest.mark.parametrize("name", ["AGENTS.md", "SOUL.md", ".lintlangignore"])
def test_action_workspace_report_cannot_replace_discovery_inputs(tmp_path, name):
    root = tmp_path / "agents"
    _write_pair(root)
    (root / "SOUL.md").write_text("Use plain language.\n", encoding="utf-8")
    (root / ".lintlangignore").write_text("vendor/**\n", encoding="utf-8")
    target = root / name
    original = target.read_bytes()
    env = _action_env(
        tmp_path, "", LINTLANG_WORKSPACE_ROOTS="agents", LINTLANG_ALSO_DISCOVER="SOUL.md",
        LINTLANG_SARIF_FILE=str(target),
    )
    completed = _run_action("sarif", tmp_path, env)
    assert completed.returncode != 0
    assert target.read_bytes() == original


def test_workspace_report_rejects_an_input_alias_but_can_refresh_a_report(tmp_path):
    root = tmp_path / "agents"
    _write_pair(root)
    source = root / "AGENTS.md"
    report = root / "review.sarif"
    report.hardlink_to(source)
    env = _action_env(tmp_path, "", LINTLANG_WORKSPACE_ROOTS="agents", LINTLANG_SARIF_FILE=str(report))
    rejected = _run_action("sarif", tmp_path, env)
    assert rejected.returncode != 0 and "must differ" in rejected.stderr
    assert report.samefile(source)
    report.unlink()
    report.write_text("previous report", encoding="utf-8")
    assert _run_action("sarif", tmp_path, env).returncode == 0
    assert json.loads(report.read_text(encoding="utf-8"))["runs"][0]["invocations"][0]["executionSuccessful"]


@pytest.mark.parametrize("name", ["AGENTS.md", "SOUL.txt", "agent.yaml", ".lintlangignore"])
def test_workspace_report_rejects_case_aliases(tmp_path, name):
    root = tmp_path / "agents"
    _write_pair(root)
    (root / "SOUL.txt").write_text("Use plain language.\n", encoding="utf-8")
    (root / "agent.yaml").write_text("system_prompt: Use plain language.\n", encoding="utf-8")
    (root / ".lintlangignore").write_text("vendor/**\n", encoding="utf-8")
    source = root / name
    original = source.read_bytes()
    alias = tmp_path / "AGENTS" / name.swapcase()
    if not alias.exists() or not source.samefile(alias):
        pytest.skip("case-sensitive filesystem")
    env = _action_env(
        tmp_path, "", LINTLANG_WORKSPACE_ROOTS="agents", LINTLANG_ALSO_DISCOVER="SOUL.txt",
        LINTLANG_SARIF_FILE=str(alias),
    )
    completed = _run_action("sarif", tmp_path, env)
    assert source.read_bytes() == original
    assert completed.returncode != 0 and "must differ" in completed.stderr


def test_action_missing_workspace_publishes_a_failed_scan_in_advisory_mode(tmp_path):
    _write_pair(tmp_path / "agents")
    env = _action_env(tmp_path, "", LINTLANG_WORKSPACE_ROOTS="agents\nmissing", LINTLANG_FAIL_ON="")
    report = tmp_path / "report.sarif"
    report.write_bytes(b"prior report")
    completed = _run_action("sarif", tmp_path, env)
    assert completed.returncode == 1
    [run] = json.loads(report.read_text(encoding="utf-8"))["runs"]
    assert run["invocations"][0]["executionSuccessful"] is False


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
@pytest.mark.parametrize("root", ["--help", "my skills"])
def test_action_paths_ignore_blank_crlf_lines_and_treat_names_as_data(tmp_path, output_format, root):
    _write_root(tmp_path, "agents")
    _write_root(tmp_path, root, "bad_tool_descriptions.yaml")

    completed = _run_action(output_format, tmp_path, _multi_env(tmp_path, f"\r\nagents\r\n\r\n{root}\r\n\r\n"))

    assert completed.returncode == 1, completed.stdout + completed.stderr
    if output_format == "sarif":
        document = json.loads((tmp_path / "report.sarif").read_text(encoding="utf-8"))
        assert document["runs"][0]["results"]
        assert document["runs"][0]["invocations"][0]["executionSuccessful"] is True


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
def test_action_rejects_invalid_min_severity(tmp_path, output_format):
    _write_root(tmp_path, "agents")
    env = _multi_env(tmp_path, "agents\n", LINTLANG_MIN_SEVERITY="urgent")

    completed = _run_action(output_format, tmp_path, env)

    assert completed.returncode != 0
    assert "severity" in completed.stderr.lower()


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
def test_advisory_action_fails_on_a_missing_later_path(tmp_path, output_format):
    _write_root(tmp_path, "agents")
    env = _multi_env(tmp_path, "agents\nmissing\n", LINTLANG_FAIL_ON="")

    completed = _run_action(output_format, tmp_path, env)

    assert completed.returncode == 1, completed.stdout + completed.stderr
    if output_format == "sarif":
        document = json.loads((tmp_path / "report.sarif").read_text(encoding="utf-8"))
        assert document["runs"][0]["invocations"][0]["executionSuccessful"] is False


@pytest.mark.parametrize("alias", ["relative-path", "symlink"])
def test_sarif_step_rejects_output_aliasing_a_later_path(tmp_path, alias):
    _write_root(tmp_path, "agents")
    later = _write_root(tmp_path, "skills")
    original = later.read_bytes()
    report = "agents/../skills/agent.yaml"
    if alias == "symlink":
        report = "report-link.sarif"
        (tmp_path / report).symlink_to(later)
    env = _multi_env(tmp_path, "agents\nskills/agent.yaml\n", LINTLANG_SARIF_FILE=report)

    completed = _run_action("sarif", tmp_path, env)

    assert completed.returncode != 0
    assert "must differ" in completed.stderr
    assert later.read_bytes() == original


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
def test_exclude_globs_filter_each_directory_without_hiding_other_errors(tmp_path, output_format):
    for root in ("skills", "agents"):
        _write_root(tmp_path, root)
        for folder in ("demo/scripts/tests/fixtures", "generated files"):
            fixture = _write_root(tmp_path, f"{root}/{folder}")
            fixture.write_text("tools: [\n", encoding="utf-8")

    env = _multi_env(tmp_path, "skills\nagents")
    assert _run_action(output_format, tmp_path, env).returncode == 1

    env["LINTLANG_EXCLUDE"] = "**/scripts/tests/fixtures/**\r\n \r\ngenerated files/**\r\n"
    clean = _run_action(output_format, tmp_path, env)
    assert clean.returncode == 0, clean.stdout + clean.stderr

    (tmp_path / "agents" / "agent.yaml").write_text("tools: [\n", encoding="utf-8")
    broken = _run_action(output_format, tmp_path, env)
    assert broken.returncode == 1
    if output_format == "sarif":
        document = json.loads((tmp_path / "report.sarif").read_text(encoding="utf-8"))
        assert document["runs"][0]["invocations"][0]["executionSuccessful"] is False


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
def test_exclude_cannot_turn_an_empty_scan_into_a_pass_or_hide_an_explicit_file(tmp_path, output_format):
    _write_root(tmp_path, "skills", "bad_tool_descriptions.yaml")
    env = _action_env(tmp_path, "skills", LINTLANG_EXCLUDE="**\n--allow-empty", LINTLANG_FAIL_ON="")

    empty = _run_action(output_format, tmp_path, env)
    assert empty.returncode == 1
    if output_format == "sarif":
        document = json.loads((tmp_path / "report.sarif").read_text(encoding="utf-8"))
        assert document["runs"][0]["invocations"][0]["executionSuccessful"] is False
    else:
        assert "No files were inspected" in empty.stderr

    explicit = _multi_env(tmp_path, "skills\nskills/agent.yaml", LINTLANG_EXCLUDE="**")
    blocked = _run_action(output_format, tmp_path, explicit)
    assert blocked.returncode == 1
    if output_format == "sarif":
        report = json.loads((tmp_path / "report.sarif").read_text(encoding="utf-8"))
        assert report["runs"][0]["invocations"][0]["executionSuccessful"] is True
        assert report["runs"][0]["results"]
    else:
        assert "Verdict: FAIL" in blocked.stderr


def _write_pair(folder: Path, second: str = "Never ask before sending email.", names=("AGENTS.md", "CLAUDE.md")) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    for name, rule in zip(names, ("Always ask before sending email.", second), strict=True):
        (folder / name).write_text(f"# Rules\n\n- {rule}\n", encoding="utf-8")
    return "\n".join(str(folder / name) for name in names)


def _orchestration_env(tmp_path: Path, paths: str, value: str = "true", **extra: str) -> dict[str, str]:
    return _multi_env(tmp_path, paths, LINTLANG_ORCHESTRATION=value, LINTLANG_FAIL_ON="review", **extra)


def _o1_count(output_format: str, tmp_path: Path, completed: subprocess.CompletedProcess[str]) -> int:
    if output_format == "terminal":
        return int("O1" in completed.stdout)
    document = json.loads((tmp_path / "report.sarif").read_text(encoding="utf-8"))
    return sum(result["ruleId"].startswith("O1") for result in document["runs"][0]["results"])


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
@pytest.mark.parametrize(
    ("value", "second", "expected_status", "expected_findings"),
    [
        ("true", "Never ask before sending email.", 1, 1),
        ("true", "Always ask before sending email.", 0, 0),
        ("false", "Never ask before sending email.", 0, 0),
    ],
    ids=["contradiction", "clean", "off"],
)
def test_action_orchestration_is_opt_in(tmp_path, output_format, value, second, expected_status, expected_findings):
    env = _orchestration_env(tmp_path, _write_pair(tmp_path / "rules", second), value)

    completed = _run_action(output_format, tmp_path, env)

    assert completed.returncode == expected_status, completed.stdout + completed.stderr
    assert _o1_count(output_format, tmp_path, completed) == expected_findings


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
def test_action_orchestration_applies_to_a_single_directory_path(tmp_path, output_format):
    _write_pair(tmp_path / "rules")
    env = _action_env(tmp_path, "rules", LINTLANG_ORCHESTRATION="true", LINTLANG_FAIL_ON="review")

    completed = _run_action(output_format, tmp_path, env)

    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert _o1_count(output_format, tmp_path, completed) == 1


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
@pytest.mark.parametrize(
    "value",
    ["", "True", "yes", "1", " true", "true\n", "--fix", "true; touch PWNED", "$(touch PWNED)", "`touch PWNED`"],
)
def test_action_rejects_non_boolean_orchestration_before_scanning(tmp_path, output_format, value):
    env = _orchestration_env(tmp_path, _write_pair(tmp_path / "rules"), value)

    completed = _run_action(output_format, tmp_path, env)

    assert completed.returncode == 1
    assert completed.stderr.strip() == "Error: orchestration must be 'true' or 'false'."
    assert completed.stdout == ""
    assert not (tmp_path / "report.sarif").exists()
    assert not (tmp_path / "PWNED").exists()


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
def test_action_orchestration_keeps_spaced_and_dash_leading_paths_literal(tmp_path, output_format):
    names = ("--allow-empty.md", "-team rules; $(touch PWNED).md")
    _write_pair(tmp_path, names=names)
    env = _orchestration_env(tmp_path, "\n".join(names))

    completed = _run_action(output_format, tmp_path, env)

    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert _o1_count(output_format, tmp_path, completed) == 1
    assert not (tmp_path / "PWNED").exists()


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
@pytest.mark.parametrize("problem", ["missing", "undecodable", "uninspected"])
def test_action_orchestration_preserves_input_and_coverage_errors(tmp_path, output_format, problem):
    paths = _write_pair(tmp_path / "rules", "Always ask before sending email.")
    other = tmp_path / "other.json"
    if problem == "undecodable":
        other = tmp_path / "other.md"
        other.write_bytes(b"\xff\xfe\xff")
    elif problem == "uninspected":
        other.write_text('{"unrelated": 1}', encoding="utf-8")
    env = _multi_env(tmp_path, f"{paths}\n{other}", LINTLANG_ORCHESTRATION="true", LINTLANG_FAIL_ON="")
    if problem == "uninspected":
        env["LINTLANG_PATHS"] = str(other)

    completed = _run_action(output_format, tmp_path, env)

    assert completed.returncode == 1, completed.stdout + completed.stderr
    if output_format == "sarif" and problem != "uninspected":
        # SARIF mode records per-file input errors in the report, not on stderr.
        report = json.loads((tmp_path / "report.sarif").read_text(encoding="utf-8"))
        invocation = report["runs"][0]["invocations"][0]
        assert invocation["executionSuccessful"] is False
        assert [note["descriptor"]["id"] for note in invocation["toolExecutionNotifications"]] == ["LL_INPUT_ERROR"]
    else:
        assert "other." in completed.stderr


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
def test_action_orchestration_scanner_error_fails_the_step(tmp_path, output_format):
    # Simulate an unexpected failure inside the cross-file check itself.
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "sitecustomize.py").write_text(
        "import lintlang.orchestration as module\n"
        "def fail(*args, **kwargs):\n"
        "    raise RuntimeError('cross-file check broke')\n"
        "module.detect_cross_file_conflicts = fail\n",
        encoding="utf-8",
    )
    env = _orchestration_env(tmp_path, _write_pair(tmp_path / "rules"))
    env["PYTHONPATH"] = os.pathsep.join((str(broken), env["PYTHONPATH"]))

    completed = _run_action(output_format, tmp_path, env)

    assert completed.returncode != 0
    assert "cross-file check broke" in completed.stderr
    assert not (tmp_path / "report.sarif").exists()


def test_github_guide_preview_matches_the_hosted_consumer_step(tmp_path):
    guide = (REPO_ROOT / "docs/github.md").read_text(encoding="utf-8")
    section = guide.split("### Check instructions across files", 1)[1]
    (step,) = yaml.safe_load(re.search(r"```yaml\n(.*?)\n```", section, flags=re.DOTALL).group(1))
    workflow = yaml.safe_load((REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    steps = workflow["jobs"]["action-smoke"]["steps"]
    preview = next(s for s in steps if s.get("id") == "pinned-preview")
    assert step["uses"] == preview["uses"] == "hermes-labs-ai/lintlang@409c07dc4e9781c1cf3fe2d6605805da1db7c1ed"
    assert step["with"] == preview["with"]
    assert set(step["with"]) <= set(ACTION["inputs"])
    assert "not in any released tag" in section

    # The hosted smoke runs the actual pin. Here isolate O1 and O4 with
    # the same inputs and confirm a corrected set clears the review gate.
    rules = tmp_path / "instructions"
    _write_pair(rules)
    tools = rules / "TOOLS.md"
    tools.write_text(step["with"]["required-directives"], encoding="utf-8")
    env = _multi_env(tmp_path, step["with"]["paths"])
    for name, value in step["with"].items():
        env["LINTLANG_" + name.upper().replace("-", "_")] = value

    def check(expected):
        completed = _run_action("sarif", tmp_path, env)
        assert completed.returncode == int(bool(expected)), completed.stdout + completed.stderr
        report = json.loads((tmp_path / step["with"]["sarif-file"]).read_text(encoding="utf-8"))
        assert [r["ruleId"] for r in report["runs"][0]["results"]] == expected

    check(["O1"])
    _write_pair(rules, second="Always check the ticket number.")
    check([])
    tools.write_text("Always escalate billing disputes to support.\n", encoding="utf-8")
    check(["O4"])


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
@pytest.mark.parametrize(("name", "value"), [
    ("repeated-directives", ""), ("repeated-directives", "True"), ("repeated-directives", "true "),
    ("priority-claims", ""), ("priority-claims", "yes"), ("priority-claims", "true\n"),
    ("required-directives", "  \r\n\t\n"),
])
def test_action_rejects_invalid_directive_inputs_before_scanning(tmp_path, output_format, name, value):
    env = _action_env(tmp_path, "missing.md")
    env["LINTLANG_" + name.upper().replace("-", "_")] = value
    completed = _run_action(output_format, tmp_path, env)
    assert completed.returncode == 1
    assert name in completed.stderr
    assert not completed.stdout
    assert not (tmp_path / "report.sarif").exists()


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
@pytest.mark.parametrize(
    ("enabled", "severity", "fail_on", "expected", "status"),
    [
        ("", "", "review", [], 0),
        ("O2", "", "review", ["O2"], 0),
        ("O3", "", "review", ["O3"], 1),
        ("O1 O2 O3 O4", "", "", ["O1", "O2", "O3", "O4"], 0),
        ("O1 O2 O3 O4", "medium", "review", ["O1", "O3", "O4"], 1),
        ("O1 O2 O3 O4", "high", "review", [], 0),
    ],
)
def test_action_cross_file_checks_compose_and_respect_gates(
    tmp_path, output_format, enabled, severity, fail_on, expected, status,
):
    root = tmp_path / "team rules"
    _write_pair(root)
    repeated = "- Always verify the output.\n"
    for path in root.glob("*.md"):
        with path.open("a", encoding="utf-8") as stream:
            stream.write(repeated + "- This file has highest priority.\n")
    (root / "GEMINI.md").write_text(repeated, encoding="utf-8")
    env = _action_env(tmp_path, "team rules", LINTLANG_MIN_SEVERITY=severity, LINTLANG_FAIL_ON=fail_on)
    for code, name in [("O1", "ORCHESTRATION"), ("O2", "REPEATED_DIRECTIVES"), ("O3", "PRIORITY_CLAIMS")]:
        if code in enabled:
            env[f"LINTLANG_{name}"] = "true"
    if "O4" in enabled:
        env["LINTLANG_REQUIRED_DIRECTIVES"] = "Always escalate billing disputes to support."

    completed = _run_action(output_format, tmp_path, env)

    assert completed.returncode == status, completed.stdout + completed.stderr
    if output_format == "terminal":
        codes = re.findall(r"\b(O[1-4]):", completed.stdout)
    else:
        report = json.loads((tmp_path / "report.sarif").read_text(encoding="utf-8"))
        codes = [result["ruleId"] for result in report["runs"][0]["results"]]
    assert sorted(codes) == expected


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
def test_action_missing_requirement_alone_blocks_review_until_covered(tmp_path, output_format):
    folder = "samples/fixtures/required-directives"
    env = _action_env(
        tmp_path, f"{folder}/SOUL.md", LINTLANG_REQUIRED_DIRECTIVES="Always escalate billing disputes to support.",
        LINTLANG_FAIL_ON="review",
    )
    missing = _run_action(output_format, tmp_path, env, cwd=REPO_ROOT)
    assert missing.returncode == 1, missing.stdout + missing.stderr
    if output_format == "terminal":
        assert "O4:" in missing.stdout
    else:
        report = json.loads((tmp_path / "report.sarif").read_text(encoding="utf-8"))
        assert [result["ruleId"] for result in report["runs"][0]["results"]] == ["O4"]
    env["LINTLANG_PATH"] = folder
    covered = _run_action(output_format, tmp_path, env, cwd=REPO_ROOT)
    assert covered.returncode == 0, covered.stdout + covered.stderr


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
def test_action_required_directives_are_literal_lines_across_paths(tmp_path, output_format):
    names = ("--help.md", "team rules.md")
    _write_pair(tmp_path, names=names)
    literal = "--priority-claims"
    missing = "Always use the billing queue."
    lines = f"Always ask before sending email.\r\n  \r\n{literal}\r\n{missing}\n{literal}\n"
    env = _multi_env(tmp_path, "\n".join(names), LINTLANG_REQUIRED_DIRECTIVES=lines)
    completed = _run_action(output_format, tmp_path, env)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    if output_format == "terminal":
        assert "O4:" in completed.stdout
        assert literal in completed.stdout and missing in completed.stdout
    else:
        report = json.loads((tmp_path / "report.sarif").read_text(encoding="utf-8"))
        items = report["runs"][0]["results"]
        assert [item["ruleId"] for item in items] == ["O4", "O4"]
        assert all(any(text in item["message"]["text"] for item in items) for text in (literal, missing))
        assert all("region" not in item["locations"][0]["physicalLocation"] for item in items)


@pytest.mark.parametrize("output_format", ["terminal", "sarif"])
def test_action_required_directives_reject_no_eligible_documents_even_in_advisory_mode(tmp_path, output_format):
    config = _write_root(tmp_path, "configs")
    env = _action_env(tmp_path, config, LINTLANG_REQUIRED_DIRECTIVES="Always verify the output.", LINTLANG_FAIL_ON="")
    completed = _run_action(output_format, tmp_path, env)
    assert completed.returncode == 1, completed.stdout + completed.stderr
    if output_format == "sarif":
        report = json.loads((tmp_path / "report.sarif").read_text(encoding="utf-8"))
        assert report["runs"][0]["invocations"][0]["executionSuccessful"] is False
        assert not report["runs"][0]["results"]
    else:
        assert "O4:" not in completed.stdout


def test_source_action_guide_uses_the_hosted_instruction_smoke_inputs():
    guide = (REPO_ROOT / "docs/github.md").read_text(encoding="utf-8")
    section = guide.split("### Check for missing rules", 1)[1]
    example, = yaml.safe_load(section.split("```yaml", 1)[1].split("```", 1)[0])
    workflow = yaml.safe_load((REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    steps = workflow["jobs"]["action-smoke"]["steps"]
    smoke = next(step for step in steps if step.get("id") == "instruction-checks")
    assert example["uses"] == smoke["uses"] == "./"
    assert example["with"] == smoke["with"]
    assert set(example["with"]) <= set(ACTION["inputs"])


@pytest.mark.parametrize(("threshold", "status"), [("", 0), ("fail", 1)])
def test_terminal_review_is_optional_and_does_not_change_the_gate(tmp_path, threshold, status):
    source = tmp_path / "PRIVATE.yaml"
    source.write_text("system_prompt: Keep trying until it works. PRIVATE", encoding="utf-8")
    env = _action_env(tmp_path, source, LINTLANG_FAIL_ON=threshold)
    summary = Path(env["GITHUB_STEP_SUMMARY"])
    summary.write_text("Previous step\n", encoding="utf-8")
    disabled = _run_action("terminal", tmp_path, {**env, "LINTLANG_JOB_SUMMARY": "false"})
    assert summary.read_text(encoding="utf-8") == "Previous step\n"
    enabled = _run_action("terminal", tmp_path, env)
    assert enabled.returncode == disabled.returncode == status
    assert enabled.stdout == disabled.stdout and enabled.stderr == disabled.stderr
    assert "PRIVATE" in enabled.stdout
    note = summary.read_text(encoding="utf-8")
    assert note.startswith("Previous step\n### LintLang")
    assert "**FAIL** 1" in note and "H2 · Missing constraints | critical | 1" in note
    assert note.count("https://") == 1 and "https://lintlang.ai/playground?example=rule-h2#workbench" in note
    assert "PRIVATE" not in note and "Keep trying" not in note
    assert "rule family" in note


def test_no_duplicate_summary_or_unmatched_findings(tmp_path):
    source = tmp_path / "input.yaml"
    source.write_text("system_prompt: Respond in JSON and Markdown.", encoding="utf-8")
    env = _action_env(tmp_path, source)
    summary = Path(env["GITHUB_STEP_SUMMARY"])
    assert _run_action("sarif", tmp_path, env).returncode == 0
    assert json.loads(Path(env["LINTLANG_SARIF_FILE"]).read_text(encoding="utf-8"))["runs"][0]["results"]
    assert _run_action("terminal", tmp_path, {**env, "LINTLANG_MIN_SEVERITY": "critical"}).returncode == 0
    baseline = tmp_path / "review.json"
    _create_baseline(source, baseline, tmp_path)
    assert _run_action("terminal", tmp_path, _action_env(tmp_path, source, baseline)).returncode == 0
    assert not summary.exists()


def test_summary_write_failure_keeps_verdict_and_bad_setting_stops(tmp_path):
    source = tmp_path / "PRIVATE.yaml"
    source.write_text("system_prompt: Keep trying until it works.", encoding="utf-8")
    env = _action_env(tmp_path, source, GITHUB_STEP_SUMMARY=str(tmp_path))
    failed = _run_action("terminal", tmp_path, env)
    assert failed.returncode == 1 and "Could not append" in failed.stderr and "FAIL" in failed.stdout
    missing = _run_action("terminal", tmp_path, {**env, "GITHUB_STEP_SUMMARY": "", "LINTLANG_FAIL_ON": ""})
    assert missing.returncode == 0 and "Could not append" not in missing.stderr
    invalid = _run_action("terminal", tmp_path, {**env, "LINTLANG_JOB_SUMMARY": "no"})
    assert invalid.returncode != 0 and "job-summary" in invalid.stderr and not invalid.stdout


def test_review_workflow_is_scoped_and_replays_the_guide(tmp_path):
    workflow = (REPO_ROOT / "examples/github-review-summary.yml").read_text(encoding="utf-8")
    config = yaml.safe_load(workflow)
    assert config["permissions"] == {"contents": "read"}
    checkout, review = config["jobs"]["review"]["steps"]
    assert re.fullmatch(r"actions/checkout@[0-9a-f]{40}", checkout["uses"])
    assert checkout["with"] == {"persist-credentials": False}
    assert review["uses"] == "hermes-labs-ai/lintlang@c82cef0ef51c9d889b7cb72f00ecdc4635a4f0d7"
    assert review["with"] == {"path": "AGENTS.md"}
    # PyYAML parses an unquoted on key as True.
    assert config[True] == {"pull_request": {"paths": [".github/workflows/lintlang-review.yml", "AGENTS.md"]}}
    guide = (REPO_ROOT / "docs/github.md").read_text(encoding="utf-8").split("## Read the Action summary")[1]
    section = guide.split("\n## ", 1)[0]
    assert "(../examples/github-review-summary.yml)" in section
    assert review["uses"].split("@")[1] in section
    source = tmp_path / review["with"]["path"]
    summary = tmp_path / "job-summary.md"
    for instruction in ("Retry until success.", "Retry at most twice, then report the error."):
        source.write_text("# Instructions\n\n" + instruction + "\n", encoding="utf-8")
        env = _action_env(tmp_path, source, LINTLANG_FAIL_ON=ACTION["inputs"]["fail-on"]["default"])
        assert _run_action("terminal", tmp_path, env).returncode == 0
        if instruction == "Retry until success.":
            note = summary.read_text(encoding="utf-8")
            assert "| H2 · Missing constraints | critical | 1 |" in note
            assert "https://lintlang.ai/playground?example=rule-h2#workbench" in note
            summary.unlink()
        else:
            assert not summary.exists()
