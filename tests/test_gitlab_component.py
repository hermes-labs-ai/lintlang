"""The GitLab CI/CD component keeps the copyable job's contract and handles inputs safely."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import lintlang

ROOT = Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "templates" / "code-quality.yml"
EXAMPLE = ROOT / "examples" / "gitlab-code-quality.yml"
SYNC = ROOT / "scripts" / "sync-version-docs.py"
GUIDE = ROOT / "docs" / "gitlab.md"
INPUT = re.compile(r"\$\[\[\s*inputs\.([A-Za-z0-9_-]+)\s*\]\]")
FREE_FORM = {"path": "LINTLANG_SCAN_PATH", "baseline": "LINTLANG_SCAN_BASELINE"}
STABLE_RELEASE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
REPORTS = ("gl-code-quality-report.json", "lintlang-full.json")

needs_posix_shell = pytest.mark.skipif(
    os.name == "nt" or shutil.which("sh") is None, reason="GitLab job scripts run in a POSIX shell"
)


def _documents() -> tuple[dict, dict]:
    header, body = yaml.safe_load_all(COMPONENT.read_text(encoding="utf-8"))
    return header, body


def _inputs() -> dict[str, dict]:
    return _documents()[0]["spec"]["inputs"]


def _validate(name: str, value: str) -> None:
    spec = _inputs()[name]
    if "options" in spec and value not in spec["options"]:
        raise ValueError(f"{name}: {value!r} is not an allowed option")
    # GitLab anchors with RE2, where `$` never matches before a trailing newline.
    if "regex" in spec and re.fullmatch(spec["regex"], value) is None:
        raise ValueError(f"{name}: {value!r} does not match {spec['regex']!r}")


def _interpolate(**overrides: str) -> dict:
    """Apply inputs the way GitLab does: to keys and string values after YAML parsing."""
    inputs = {name: spec.get("default") for name, spec in _inputs().items()}
    for name, value in overrides.items():
        name = name.replace("_", "-")
        assert name in inputs, name
        inputs[name] = value
    for name, value in inputs.items():
        assert value is not None, f"{name} has no default"
        _validate(name, value)

    def visit(node):
        if isinstance(node, dict):
            return {visit(key): visit(value) for key, value in node.items()}
        if isinstance(node, list):
            return [visit(item) for item in node]
        if isinstance(node, str):
            return INPUT.sub(lambda match: str(inputs[match.group(1)]), node)
        return node

    return visit(_documents()[1])


def _current_pin() -> str:
    """The GitLab pins follow the package version only for a stable X.Y.Z release."""
    pin = _inputs()["lintlang-version"]["default"]
    if STABLE_RELEASE.fullmatch(lintlang.__version__):
        assert pin == lintlang.__version__
    assert STABLE_RELEASE.fullmatch(pin), pin
    return pin


def _job(**overrides: str) -> tuple[str, dict]:
    jobs = _interpolate(**overrides)
    assert len(jobs) == 1
    return next(iter(jobs.items()))


def _environment(job: dict, bin_dir: Path, temp_dir: Path | None = None) -> dict[str, str]:
    env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
        "PYTHONPATH": str(ROOT / "src"),
    }
    if temp_dir is not None:
        env["TMPDIR"] = str(temp_dir)
    for name, value in job["variables"].items():
        assert isinstance(value, dict) and value["expand"] is False, name
        env[name] = value["value"]
    return env


def _run_script(
    job: dict, workdir: Path, bin_dir: Path, temp_dir: Path | None = None
) -> subprocess.CompletedProcess:
    # GitLab runs each script entry in one shell session with errexit enabled.
    script = "set -e\n" + "\n".join(job["script"])
    return subprocess.run(
        ["sh", "-c", script], cwd=workdir, env=_environment(job, bin_dir, temp_dir),
        text=True, capture_output=True, check=False,
    )


def _shim(bin_dir: Path, body: str) -> None:
    bin_dir.mkdir(exist_ok=True)
    shim = bin_dir / "lintlang"
    shim.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    shim.chmod(0o755)


def test_component_uses_gitlab_component_layout_and_declares_every_input():
    header, body = _documents()
    used = set(INPUT.findall(COMPONENT.read_text(encoding="utf-8").split("\n---\n", 1)[1]))

    assert set(header) == {"spec"}
    assert set(header["spec"]) == {"inputs"}
    assert used == set(_inputs())
    assert all(spec.get("description") for spec in _inputs().values())
    assert len(body) == 1


def test_component_defaults_preserve_the_copyable_job():
    name, job = _job()
    example_name, example = next(iter(yaml.safe_load(EXAMPLE.read_text(encoding="utf-8")).items()))

    assert name == example_name == "lintlang-code-quality"
    for key in ("image", "stage", "rules", "artifacts"):
        assert job[key] == example[key], key
    assert job["artifacts"]["reports"] == {"codequality": "gl-code-quality-report.json"}
    assert job["artifacts"]["when"] == "always"
    assert _inputs()["fail-on"]["default"] == "fail"
    assert example["variables"] == {"LINTLANG_SCAN_PATH": job["variables"]["LINTLANG_SCAN_PATH"]}
    assert "--fail-on fail" in example["script"][0]
    assert example["before_script"] == [f"python -m pip install lintlang=={_current_pin()}"]


def test_component_pins_the_current_release_exactly():
    _, job = _job()

    assert job["before_script"] == [
        f"python -m pip install --disable-pip-version-check lintlang=={_current_pin()}"
    ]
    _, pinned = _job(lintlang_version="0.8.0")
    assert pinned["before_script"][0].endswith(" lintlang==0.8.0")


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("lintlang-version", "0.9"),
        ("lintlang-version", ">=0.9.0"),
        ("lintlang-version", "0.9.0 --index-url https://example.invalid"),
        ("lintlang-version", "0.9.0\n"),
        ("lintlang-version", "1.2.3+local"),
        ("lintlang-version", "1.2.3-beta"),
        ("lintlang-version", "1.2.3rc1"),
        ("lintlang-version", "1.2.3.post1"),
        ("fail-on", "block"),
        ("fail-on", ""),
        ("path", ""),
        ("path", "--write-baseline=AGENTS.md"),
        ("path", "AGENTS.md\nexit 0"),
        ("baseline", "-x"),
        ("baseline", "base\rline.json"),
        ("job-name", ".hidden"),
        ("job-name", "job\nname"),
    ],
)
def test_component_rejects_unsafe_or_malformed_inputs(name, value):
    with pytest.raises(ValueError):
        _validate(name, value)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("path", ".cursor/rules"),
        ("path", "agent prompts/system $HOME; `id`.md"),
        ("baseline", ".lintlang-baseline.json"),
        ("job-name", "lintlang: docs"),
        ("lintlang-version", "0.10.0"),
    ],
)
def test_component_accepts_ordinary_values(name, value):
    _validate(name, value)


def test_free_form_inputs_reach_the_shell_only_as_literal_variables():
    marker = "agent prompts/$(touch pwned)"
    _, job = _job(path=marker, baseline="base;line.json")
    commands = "\n".join(job["before_script"] + job["script"])

    assert marker not in commands and "base;line.json" not in commands
    assert job["variables"] == {
        "LINTLANG_SCAN_PATH": {"value": marker, "expand": False},
        "LINTLANG_SCAN_BASELINE": {"value": "base;line.json", "expand": False},
    }
    raw_job = next(iter(_documents()[1].values()))
    raw_commands = "\n".join(raw_job["before_script"] + raw_job["script"])
    for name, variable in FREE_FORM.items():
        assert f"inputs.{name}" not in raw_commands
        assert f'"${variable}"' in commands


@needs_posix_shell
@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, ["--fail-on", "fail", "--", "AGENTS.md"]),
        ({"fail_on": "review"}, ["--fail-on", "review", "--", "AGENTS.md"]),
        ({"fail_on": "none"}, ["--", "AGENTS.md"]),
        (
            {"path": "agent prompts/$(touch pwned)", "baseline": "b;touch pwned.json"},
            ["--fail-on", "fail", "--baseline", "b;touch pwned.json", "--", "agent prompts/$(touch pwned)"],
        ),
    ],
)
def test_job_script_passes_exact_arguments(tmp_path, overrides, expected):
    _, job = _job(**overrides)
    calls = tmp_path / "calls.jsonl"
    _shim(
        tmp_path / "bin",
        f'"{sys.executable}" -c \'import json, sys; '
        f'open(sys.argv[1], "a").write(json.dumps(sys.argv[2:]) + "\\n")\' "{calls}" "$@"\necho "[]"',
    )

    result = _run_script(job, tmp_path, tmp_path / "bin")

    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "pwned").exists()
    recorded = [json.loads(line) for line in calls.read_text(encoding="utf-8").splitlines()]
    assert recorded == [
        ["scan", "--format", "gitlab", *expected],
        ["scan", "--format", "json", *expected],
    ]


@needs_posix_shell
def test_job_script_returns_the_report_status_before_the_full_report_status(tmp_path):
    _, job = _job()
    _shim(tmp_path / "bin", 'case "$3" in gitlab) echo "[]"; exit 2;; *) echo "{}"; exit 1;; esac')

    result = _run_script(job, tmp_path, tmp_path / "bin")

    assert result.returncode == 2
    assert (tmp_path / "gl-code-quality-report.json").read_text(encoding="utf-8") == "[]\n"
    assert (tmp_path / "lintlang-full.json").read_text(encoding="utf-8") == "{}\n"


@needs_posix_shell
@pytest.mark.parametrize(("fail_on", "status"), [("fail", 1), ("review", 1), ("none", 0)])
def test_job_script_writes_real_code_quality_reports(tmp_path, fail_on, status):
    (tmp_path / ".git").mkdir()
    (tmp_path / "agents").mkdir()
    shutil.copyfile(ROOT / "samples" / "bad_tool_descriptions.yaml", tmp_path / "agents" / "tools.yaml")
    _shim(tmp_path / "bin", f'exec "{sys.executable}" -m lintlang "$@"')
    _, job = _job(path="agents", fail_on=fail_on)

    result = _run_script(job, tmp_path, tmp_path / "bin")

    assert result.returncode == status, result.stderr
    report = json.loads((tmp_path / "gl-code-quality-report.json").read_text(encoding="utf-8"))
    assert report and {issue["location"]["path"] for issue in report} == {"agents/tools.yaml"}
    assert {"critical", "blocker"} & {issue["severity"] for issue in report}
    full = json.loads((tmp_path / "lintlang-full.json").read_text(encoding="utf-8"))
    assert full


@needs_posix_shell
@pytest.mark.parametrize(
    ("sample", "fail_on", "status", "reported"),
    [
        ("clean_config.yaml", "fail", 0, set()),
        ("bad_tool_descriptions.yaml", "fail", 1, {"agent.yaml"}),
        ("bad_tool_descriptions.yaml", "none", 0, {"agent.yaml"}),
    ],
)
def test_job_script_scans_the_repository_root_without_reading_its_own_reports(
    tmp_path, sample, fail_on, status, reported
):
    repo, temp = tmp_path / "repo", tmp_path / "tmp"
    (repo / ".git").mkdir(parents=True)
    temp.mkdir()
    shutil.copyfile(ROOT / "samples" / sample, repo / "agent.yaml")
    _shim(tmp_path / "bin", f'exec "{sys.executable}" -m lintlang "$@"')
    _, job = _job(path=".", fail_on=fail_on)

    result = _run_script(job, repo, tmp_path / "bin", temp)

    assert result.returncode == status, result.stderr
    assert "Input error" not in result.stderr
    report = json.loads((repo / "gl-code-quality-report.json").read_text(encoding="utf-8"))
    assert {issue["location"]["path"] for issue in report} == reported
    full = json.loads((repo / "lintlang-full.json").read_text(encoding="utf-8"))
    assert [entry["file"] for entry in full] == ["agent.yaml"]
    assert list(temp.iterdir()) == []


@needs_posix_shell
def test_job_script_publishes_report_names_only_after_both_scans(tmp_path):
    seen = tmp_path / "seen.txt"
    _shim(
        tmp_path / "bin",
        f'for name in {" ".join(REPORTS)}; do [ -e "$name" ] && echo "$3:$name" >> "{seen}"; done\n'
        'case "$3" in gitlab) echo "[]"; exit 1;; *) echo "{}"; exit 0;; esac',
    )
    repo = tmp_path / "repo"
    repo.mkdir()
    _, job = _job(path=".")

    result = _run_script(job, repo, tmp_path / "bin", tmp_path)

    assert result.returncode == 1
    assert not seen.exists()
    assert [(repo / name).read_text(encoding="utf-8") for name in REPORTS] == ["[]\n", "{}\n"]


@needs_posix_shell
def test_copyable_job_ignores_only_its_own_root_artifacts_on_first_and_recurring_runs(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    temp = repo / "runner tmp"
    temp.mkdir()
    instructions = repo / "agent inputs"
    instructions.mkdir()
    shutil.copyfile(ROOT / "samples" / "clean_config.yaml", instructions / "agent.yaml")
    _shim(tmp_path / "bin", f'exec "{sys.executable}" -m lintlang "$@"')
    job = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))["lintlang-code-quality"]
    job["variables"]["LINTLANG_SCAN_PATH"]["value"] = "./"

    for run in ("first", "recurring"):
        if run == "recurring":
            # A canceled earlier job or restored cache can leave empty report files.
            for report in REPORTS:
                (repo / report).write_text("", encoding="utf-8")
        result = _run_script(job, repo, tmp_path / "bin", temp)
        assert result.returncode == 0, (run, result.stderr)
        assert json.loads((repo / REPORTS[0]).read_text(encoding="utf-8")) == []
        full = json.loads((repo / REPORTS[1]).read_text(encoding="utf-8"))
        assert [entry["file"] for entry in full] == ["agent inputs/agent.yaml"]
        assert list(temp.iterdir()) == []

    nested = instructions / REPORTS[1]
    nested.write_text("{", encoding="utf-8")
    result = _run_script(job, repo, tmp_path / "bin", temp)
    assert result.returncode == 1
    assert "agent inputs/lintlang-full.json" in result.stderr
    assert json.loads((repo / REPORTS[0]).read_text(encoding="utf-8")) == []
    assert json.loads((repo / REPORTS[1]).read_text(encoding="utf-8"))
    assert list(temp.iterdir()) == []


GITLAB_PIN_FILES = (Path("examples/gitlab-code-quality.yml"), Path("templates/code-quality.yml"))


def _sync_gitlab_pins(root: Path, version: str) -> tuple[list[str], str, str]:
    for relative in GITLAB_PIN_FILES:
        destination = root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes((ROOT / relative).read_bytes())
    command = [sys.executable, str(SYNC), "--version", version, "--root", str(root)]
    changed = subprocess.run(command, text=True, capture_output=True, check=True).stdout.splitlines()
    assert subprocess.run([*command, "--check"], text=True, capture_output=True, check=True).stdout == ""
    header = next(yaml.safe_load_all((root / GITLAB_PIN_FILES[1]).read_text(encoding="utf-8")))
    pin = header["spec"]["inputs"]["lintlang-version"]
    assert re.fullmatch(pin["regex"], pin["default"]), "GitLab would reject the synchronized default"
    assert "(0.8.0 or later)" in pin["description"]
    return changed, pin["default"], (root / GITLAB_PIN_FILES[0]).read_text(encoding="utf-8")


def test_release_sync_moves_component_and_example_pins_together_for_a_stable_release(tmp_path):
    changed, default, example = _sync_gitlab_pins(tmp_path, "1.2.3")

    assert changed == [str(relative) for relative in GITLAB_PIN_FILES]
    assert default == "1.2.3"
    assert "python -m pip install lintlang==1.2.3" in example


@pytest.mark.parametrize("version", ["1.2.3rc1", "1.2.3.dev1", "1.2.3.post1", "1.2.3-beta", "1.2.3+local"])
def test_release_sync_keeps_the_prior_stable_gitlab_pins_for_other_versions(tmp_path, version):
    changed, default, example = _sync_gitlab_pins(tmp_path, version)

    assert changed == []
    assert default == _current_pin()
    assert example == EXAMPLE.read_text(encoding="utf-8")


def test_catalog_quickstart_pins_scanner_with_mixed_input_error_fix():
    guide = GUIDE.read_text(encoding="utf-8")
    example = guide.split("```yaml\n", 1)[1].split("```", 1)[0]
    include, = yaml.safe_load(example)["include"]

    component = "gitlab.com/rbosch1/lintlang-ci/code-quality@1.0.1"
    assert include["component"] == component
    assert include["inputs"]["lintlang-version"] == "0.10.0"

    for name in ("llms.txt", "llms-full.txt"):
        reference = (ROOT / name).read_text(encoding="utf-8")
        paragraph = next((p for p in reference.split("\n\n") if f"`{component}`" in p), "")
        text = " ".join(paragraph.split())
        assert "default scanner is 0.10.0." in text, name
        assert 'component 1.0.0, set `lintlang-version: "0.10.0"`' in text, name


def test_guide_documents_every_input_and_a_fixed_revision():
    guide = GUIDE.read_text(encoding="utf-8")

    for name in _inputs():
        assert f"| `{name}` |" in guide, name
    assert "/templates/code-quality.yml" in guide
    assert "do not use a branch" in guide
    assert "@main" not in guide and "/main/templates/" not in guide and "~latest" not in guide
