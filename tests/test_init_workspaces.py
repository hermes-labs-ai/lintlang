"""Generated GitHub workflows for independently discovered instruction roots."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from lintlang.cli import main

ACTION = "hermes-labs-ai/lintlang@10561e8f45db1058776a17f800025090bf342476"
WORKFLOW = Path(".github/workflows/lintlang.yml")
MODE = ("--cross-file-preview", "--independent-roots")
RULE = "Always report delivery errors to support."
OPTIONS = ("--also-discover", "SOUL.md", "--also-discover", "TOOLS.md", "--require-directive", RULE)
CHECKS = {"orchestration": "true", "repeated-directives": "true", "priority-claims": "true"}


@pytest.fixture
def repository(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.chdir(root)
    Path(".git").mkdir()
    Path("alpha/sub").mkdir(parents=True)
    Path("beta").mkdir()
    Path("alpha/AGENTS.md").write_text("Use plain language.\n", encoding="utf-8")
    Path("beta/TOOLS.md").write_text(RULE + "\n", encoding="utf-8")
    return root


def _scan_step(path, advisory=False):
    jobs = yaml.safe_load(path.read_bytes())["jobs"]
    assert ("upload-sarif" in jobs) is not advisory
    job = jobs["inspect-instructions" if advisory else "scan"]
    [step] = [s for s in job["steps"] if s.get("uses", "").startswith("hermes-labs-ai/lintlang@")]
    assert step["uses"] == ACTION
    return step


@pytest.mark.parametrize("advisory", [False, True])
def test_workspace_inputs_and_review_policy_are_idempotent(repository, advisory, capsys):
    args = ["init", "--github", *MODE, "--path", "alpha", "--path", "beta", *OPTIONS]
    if advisory:
        args.append("--advisory")
    assert main(args) == 0
    path = WORKFLOW.with_name("lintlang-advisory.yml") if advisory else WORKFLOW
    original = path.read_bytes()
    inputs = _scan_step(path, advisory)["with"]
    policy = {"job-summary": "false"} if advisory else {"fail-on": "review", "sarif-file": "lintlang.sarif"}
    assert inputs == {
        **CHECKS, **policy, "workspace-roots": "alpha\nbeta", "also-discover": "SOUL.md\nTOOLS.md",
        "required-directives": RULE,
    }
    capsys.readouterr()
    assert main(args) == 0
    assert "Up to date" in capsys.readouterr().out
    assert path.read_bytes() == original


def test_single_workspace_still_uses_discovery_without_extra_names_or_rules(repository):
    assert main(["init", "--github", *MODE, "--path", "./alpha"]) == 0
    assert _scan_step(WORKFLOW)["with"] == {
        **CHECKS, "workspace-roots": "alpha", "fail-on": "review", "sarif-file": "lintlang.sarif",
    }


@pytest.mark.parametrize("options", [
    ("--independent-roots", "--path", "alpha"),
    ("--cross-file-preview", "--path", "alpha", "--also-discover", "TOOLS.md"),
    MODE,
    (*MODE, "--path", "alpha", "--path", "missing"),
    (*MODE, "--path", "alpha/AGENTS.md"),
    (*MODE, "--path", "../outside"),
    (*MODE, "--path", "${{ github.ref }}"),
    (*MODE, "--path", "alpha", "--path", "alpha"),
    (*MODE, "--path", "alpha", "--path", "alpha/sub/.."),
    (*MODE, "--path", "alpha/sub", "--path", "alpha"),
    (*MODE, "--path", "alpha", "--path", "alpha/sub"),
    (*MODE, "--path", "alpha", "--require-directive", "Check ${{ github.ref }}."),
    (*MODE, "--path", "alpha", "--also-discover", "${{ github.ref }}.md"),
])
def test_invalid_options_never_create_or_replace_workflow(repository, options):
    (repository.parent / "outside").mkdir()
    Path("${{ github.ref }}").mkdir()
    args = ["init", "--github", *options]
    assert main(args) != 0
    assert not WORKFLOW.parent.exists()
    WORKFLOW.parent.mkdir(parents=True)
    original = b"name: existing\n"
    WORKFLOW.write_bytes(original)
    assert main([*args, "--force"]) != 0
    assert WORKFLOW.read_bytes() == original


@pytest.mark.parametrize("name", ["", "*.md", "x/TOOLS.md", "rules.yaml", " SOUL.md", "x\ny.md"])
def test_invalid_extra_name_is_a_usage_error_even_with_force(repository, name):
    WORKFLOW.parent.mkdir(parents=True)
    original = b"name: existing\n"
    WORKFLOW.write_bytes(original)
    args = ["init", "--github", *MODE, "--path", "alpha", "--also-discover", "SOUL.md", "--force"]
    with pytest.raises(SystemExit) as exc:
        main([*args, "--also-discover", name])
    assert exc.value.code == 2
    assert WORKFLOW.read_bytes() == original


def test_workspace_alias_cannot_duplicate_an_existing_root(repository):
    try:
        Path("alias").symlink_to("alpha", target_is_directory=True)
    except OSError as error:
        if getattr(error, "winerror", None) == 1314:
            pytest.skip("Windows symlink privilege unavailable")
        raise
    assert main(["init", "--github", *MODE, "--path", "alpha", "--path", "alias"]) != 0
    assert not WORKFLOW.exists()


def test_also_discover_does_not_break_the_advisory_abbreviation(repository):
    assert main(["init", "--github", "--path", "alpha", "--a"]) == 0
    assert WORKFLOW.with_name("lintlang-advisory.yml").exists()
    assert not WORKFLOW.exists()


def test_workspace_initializer_matches_pinned_ci_consumer(repository):
    source = Path(__file__).resolve().parents[1]
    ci = yaml.safe_load((source / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    [smoke] = [s for s in ci["jobs"]["action-smoke"]["steps"] if s.get("id") == "pinned-workspaces"]
    args = ["init", "--github", *MODE]
    for name in ("parcels", "letters"):
        root = Path("samples/fixtures/independent-roots") / name
        root.mkdir(parents=True)
        args.extend(["--path", root.as_posix()])
    assert main([*args, *OPTIONS]) == 0
    step = _scan_step(WORKFLOW)
    guide = (source / "docs/github.md").read_text(encoding="utf-8")
    section = guide.split("### Check independent workspaces", 1)[1]
    [example] = yaml.safe_load(section.split("```yaml", 1)[1].split("```", 1)[0])
    for consumer in (smoke, example):
        assert consumer["uses"] == step["uses"]
        assert consumer["with"] == step["with"]
