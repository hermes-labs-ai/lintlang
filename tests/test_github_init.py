"""Tests for the one-command GitHub Actions initializer."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from lintlang.cli import main

LINTLANG_V100_SHA = "ae37a92399350e66dcc2110d6d97373264a1a151"
CHECKOUT_V7_SHA = "3d3c42e5aac5ba805825da76410c181273ba90b1"
SARIF_PATH = Path(".github/workflows/lintlang.yml")
ADVISORY_PATH = Path(".github/workflows/lintlang-advisory.yml")
UPLOAD_ARTIFACT_V7_SHA = "043fb46d1a93c77aae656e7c1c64a875d1fc6a0a"
DOWNLOAD_ARTIFACT_V8_SHA = "3e5f45b2cfb9172054b4087a40e8e0b5a5461e7c"
UPLOAD_SARIF_V4_SHA = "5595ccaf912efad79be6eef63a5619ff05969be3"
FORK_SAFE_UPLOAD_CONDITION = (
    "always() && (github.event_name == 'push' || "
    "(github.actor != 'dependabot[bot]' && "
    "github.event.pull_request.head.repo.full_name == github.repository))"
)


def _repository(tmp_path: Path) -> Path:
    root = tmp_path / "repository"
    root.mkdir()
    (root / ".git").mkdir()
    (root / "AGENTS.md").write_text("# Agent instructions\n", encoding="utf-8")
    return root


def test_init_github_creates_pinned_sarif_workflow(tmp_path, monkeypatch, capsys):
    root = _repository(tmp_path)
    nested = root / "packages" / "worker"
    nested.mkdir(parents=True)
    monkeypatch.chdir(nested)

    assert main(["init", "--github"]) == 0

    workflow = root / SARIF_PATH
    text = workflow.read_text(encoding="utf-8")
    document = yaml.safe_load(text)
    assert "permissions" not in document
    assert set(document[True]) == {"pull_request", "push"}
    assert "pull_request_target" not in text

    scan = document["jobs"]["scan"]
    upload = document["jobs"]["upload-sarif"]
    assert scan["permissions"] == {"contents": "read"}
    assert upload["permissions"] == {
        "actions": "read",
        "contents": "read",
        "security-events": "write",
    }
    assert upload["needs"] == "scan"
    assert upload["if"] == FORK_SAFE_UPLOAD_CONDITION

    checkout, lintlang, preserve = scan["steps"]
    upload_checkout, download, sarif_upload = upload["steps"]
    assert checkout["uses"] == upload_checkout["uses"] == f"actions/checkout@{CHECKOUT_V7_SHA}"
    assert checkout["with"]["persist-credentials"] is False
    assert lintlang["uses"] == f"hermes-labs-ai/lintlang@{LINTLANG_V100_SHA}"
    assert lintlang["with"] == {
        "path": "AGENTS.md",
        "fail-on": "fail",
        "sarif-file": "lintlang.sarif",
    }
    assert "continue-on-error" not in lintlang
    assert preserve["if"] == "always()"
    assert preserve["uses"] == f"actions/upload-artifact@{UPLOAD_ARTIFACT_V7_SHA}"
    assert preserve["with"] == {
        "name": "lintlang-sarif",
        "path": "lintlang.sarif",
        "if-no-files-found": "error",
    }
    assert upload_checkout["with"]["persist-credentials"] is False
    assert download["uses"] == f"actions/download-artifact@{DOWNLOAD_ARTIFACT_V8_SHA}"
    assert download["with"]["name"] == preserve["with"]["name"]
    assert sarif_upload["uses"] == f"github/codeql-action/upload-sarif@{UPLOAD_SARIF_V4_SHA}"
    assert sarif_upload["with"]["sarif_file"] == preserve["with"]["path"]
    assert f"lintlang@{LINTLANG_V100_SHA} # v1.0.0" in text
    out = capsys.readouterr().out
    assert f"Created: {SARIF_PATH}" in out
    assert f"Review before committing: {SARIF_PATH}" in out
    assert f"Next: git status --short -- {SARIF_PATH}" in out


def test_init_github_advisory_creates_a_read_only_pr_workflow(tmp_path, monkeypatch, capsys):
    root = _repository(tmp_path)
    monkeypatch.chdir(root)
    assert main(["init", "--github"]) == 0
    sarif_path = root / SARIF_PATH
    sarif_before = sarif_path.read_bytes()
    capsys.readouterr()

    assert main(["init", "--github", "--advisory"]) == 0

    document = yaml.safe_load((root / ADVISORY_PATH).read_text(encoding="utf-8"))
    assert document[True] == {"pull_request": None}
    assert document["permissions"] == {"contents": "read"}
    assert list(document["jobs"]) == ["inspect-instructions"]
    checkout, scan = document["jobs"]["inspect-instructions"]["steps"]
    assert checkout["uses"] == f"actions/checkout@{CHECKOUT_V7_SHA}"
    assert checkout["with"] == {"persist-credentials": False}
    assert scan["name"] == "Scan agent instructions"
    assert scan["uses"] == f"hermes-labs-ai/lintlang@{LINTLANG_V100_SHA}"
    assert scan["with"] == {"path": "AGENTS.md", "job-summary": "false"}
    assert sarif_path.read_bytes() == sarif_before
    assert f"Next: git status --short -- {ADVISORY_PATH}" in capsys.readouterr().out


@pytest.mark.parametrize(("options", "destination", "other"), [
    ([], SARIF_PATH, ADVISORY_PATH),
    (["--advisory"], ADVISORY_PATH, SARIF_PATH),
])
def test_init_is_idempotent_and_requires_force_on_drift(tmp_path, monkeypatch, capsys, options, destination, other):
    root = _repository(tmp_path)
    monkeypatch.chdir(root)
    command = ["init", "--github", *options]
    workflow = root / destination
    assert main(command) == 0
    first = workflow.read_bytes()
    capsys.readouterr()
    assert main(command) == 0
    assert workflow.read_bytes() == first
    assert "Up to date" in capsys.readouterr().out

    workflow.write_bytes(b"name: existing\n")
    assert main(command) == 1
    assert workflow.read_bytes() == b"name: existing\n"
    assert f"{destination} already exists and differs" in capsys.readouterr().err

    assert main([*command, "--force"]) == 0
    assert workflow.read_bytes() == first
    assert not (root / other).exists()
    out = capsys.readouterr().out
    assert f"Review before committing: {destination}" in out
    assert f"Next: git status --short -- {destination}" in out


@pytest.mark.parametrize(
    "instruction_path",
    (
        "CLAUDE.md",
        ".github/copilot-instructions.md",
        ".github/instructions",
        "GEMINI.md",
        "SKILL.md",
        "AGENTS.override.md",
    ),
)
def test_init_github_detects_common_coding_agent_instruction_paths(
    tmp_path, monkeypatch, instruction_path
):
    root = tmp_path / "repository"
    root.mkdir()
    (root / ".git").mkdir()
    target = root / instruction_path
    if target.suffix:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("# Instructions\n", encoding="utf-8")
    else:
        target.mkdir(parents=True)
        (target / "review.instructions.md").write_text("# Instructions\n", encoding="utf-8")
    monkeypatch.chdir(root)

    assert main(["init", "--github"]) == 0

    text = (root / SARIF_PATH).read_text(encoding="utf-8")
    assert f'path: "{instruction_path}"' in text


def test_init_github_accepts_explicit_repository_relative_path(tmp_path, monkeypatch):
    root = _repository(tmp_path)
    (root / "SKILL.md").write_text("# Skill\n", encoding="utf-8")
    config = root / "config" / "agent contract.yaml"
    config.parent.mkdir()
    config.write_text("system_prompt: Be concise.\n", encoding="utf-8")
    monkeypatch.chdir(root)

    assert main(["init", "--github", "--path", "config/agent contract.yaml"]) == 0

    text = (root / SARIF_PATH).read_text(encoding="utf-8")
    assert 'path: "config/agent contract.yaml"' in text


def test_init_github_rejects_path_outside_repository(tmp_path, monkeypatch, capsys):
    root = _repository(tmp_path)
    outside = tmp_path / "private.yaml"
    outside.write_text("system_prompt: private\n", encoding="utf-8")
    monkeypatch.chdir(root)

    assert main(["init", "--github", "--path", str(outside)]) == 1

    assert not (root / SARIF_PATH).exists()
    assert "must stay inside" in capsys.readouterr().err


def test_init_github_requires_real_scan_input(tmp_path, monkeypatch, capsys):
    root = tmp_path / "repository"
    root.mkdir()
    (root / ".git").mkdir()
    monkeypatch.chdir(root)

    assert main(["init", "--github"]) == 1

    assert not (root / SARIF_PATH).exists()
    assert "rerun with --path" in capsys.readouterr().err


def test_init_github_requires_git_repository(tmp_path, monkeypatch, capsys):
    (tmp_path / "AGENTS.md").write_text("# Agent instructions\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    assert main(["init", "--github"]) == 1

    assert "must run inside a Git repository" in capsys.readouterr().err


def test_init_github_candidate_order_covers_the_recognized_primitive():
    """`init` reuses the one recognized-instruction definition, and its
    first-match order stays explicit and deterministic."""
    from lintlang.github_init import DEFAULT_INPUT_ORDER
    from lintlang.instructions import (
        RECOGNIZED_INSTRUCTION_BASENAMES,
        RECOGNIZED_INSTRUCTION_DIRECTORIES,
        RECOGNIZED_INSTRUCTION_DIRECTORY_SUFFIXES,
        RECOGNIZED_INSTRUCTION_RELATIVE_PATHS,
        is_recognized_instruction_path,
    )

    assert [candidate.as_posix() for candidate in DEFAULT_INPUT_ORDER] == [
        "AGENTS.md",
        "CLAUDE.md",
        ".github/copilot-instructions.md",
        ".github/instructions",
        "GEMINI.md",
        "agent.yaml",
        "agent.yml",
        "agent.json",
        "SKILL.md",
        ".mcp.json",
        "mcp.json",
        "AGENTS.override.md",
    ]
    assert {candidate.as_posix() for candidate in DEFAULT_INPUT_ORDER} == (
        (set(RECOGNIZED_INSTRUCTION_BASENAMES) - {".windsurfrules"})
        | set(RECOGNIZED_INSTRUCTION_RELATIVE_PATHS)
        | set(RECOGNIZED_INSTRUCTION_DIRECTORIES)
    )
    # A recognized directory is itself a candidate; the primitive answers for
    # the files inside it, in that directory's documented spelling.
    assert all(
        any(
            is_recognized_instruction_path(candidate / f"x{suffix}")
            for suffix in RECOGNIZED_INSTRUCTION_DIRECTORY_SUFFIXES
        )
        if candidate.as_posix() in RECOGNIZED_INSTRUCTION_DIRECTORIES
        else is_recognized_instruction_path(candidate)
        for candidate in DEFAULT_INPUT_ORDER
    )


def test_init_github_first_match_wins_over_later_candidates(tmp_path, monkeypatch):
    root = tmp_path / "repository"
    root.mkdir()
    (root / ".git").mkdir()
    for name in ("CLAUDE.md", "GEMINI.md", "SKILL.md", "agent.yaml"):
        (root / name).write_text("# Instructions\n", encoding="utf-8")
    monkeypatch.chdir(root)

    assert main(["init", "--github"]) == 0

    text = (root / SARIF_PATH).read_text(encoding="utf-8")
    assert 'path: "CLAUDE.md"' in text


def test_legacy_rule_is_not_automatically_sent_to_older_action(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".windsurfrules").write_text("Policy: Always run tests.", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert main(["init", "--github"]) == 1
    assert not (tmp_path / ".github/workflows/lintlang.yml").exists()
