"""Contract tests for the native pre-commit hook and its owning guide."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from lintlang.instructions import is_recognized_instruction_path

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOKS = yaml.safe_load((REPO_ROOT / ".pre-commit-hooks.yaml").read_text(encoding="utf-8"))
CHECKOUT_V7_SHA = "3d3c42e5aac5ba805825da76410c181273ba90b1"
LINTLANG_V0100_SHA = "cdc8a88c1fb212a5384728ab0a2f5e4ca74107c9"


def test_precommit_hook_is_explicit_and_advisory_by_default():
    assert len(HOOKS) == 1
    hook = HOOKS[0]
    assert hook["id"] == "lintlang"
    assert hook["entry"] == "lintlang scan"
    assert hook["language"] == "python"
    # The hook must consume pre-commit's own changed-file selection rather than
    # a hard-coded path, and must not force itself to run on unrelated commits.
    assert "args" not in hook
    assert "pass_filenames" not in hook
    assert "always_run" not in hook
    assert hook["verbose"] is True
    assert "files" in hook


def test_managed_index_example_runs_the_pinned_hook_without_filenames():
    example = REPO_ROOT / "examples/pre-commit-index/.pre-commit-config.yaml"
    (repo,) = yaml.safe_load(example.read_text(encoding="utf-8"))["repos"]
    assert repo["repo"] == "https://github.com/hermes-labs-ai/lintlang"
    assert repo["rev"] == "0db3b262dafb4cc8d8809c1594f81f15bf344451"
    (hook,) = repo["hooks"]
    assert hook["id"] == "lintlang"
    assert hook["alias"] == "lintlang-index"
    assert "entry" not in hook and "language" not in hook
    assert hook["always_run"] is True
    assert hook["pass_filenames"] is False
    assert hook["args"] == ["--git-index", "--orchestration", "--fail-on", "review"]


# Paths that must be selected by the hook's `files:` regex, and must therefore
# agree with lintlang.instructions.is_recognized_instruction_path.
RECOGNIZED_PATHS = [
    "AGENTS.md",
    "AGENTS.override.md",
    "packages/payments/AGENTS.override.md",
    "CLAUDE.md",
    "GEMINI.md",
    "SKILL.md",
    ".agents/skills/lintlang/SKILL.md",
    "docs/sub/CLAUDE.md",
    "agent.yaml",
    "agent.yml",
    "agent.json",
    ".github/copilot-instructions.md",
    ".github/instructions/foo.instructions.md",
    ".github/instructions/nested/foo.instructions.md",
    ".github/agents/reviewer.md",
    "packages/worker/.github/agents/team/reviewer.agent.md",
    ".kiro/steering/review.md",
    ".kiro/steering/nested/style.md",
    "packages/worker/.kiro/steering/review.md",
    ".claude/rules/review.md",
    ".claude/rules/.md",
    "packages/worker/.claude/rules/team/README.md",
    ".cursor/rules/style.mdc",
    ".cursor/rules/nested/review.mdc",
    "rules/style.mdc",
    "docs/page.mdc",
    ".mcp.json",
    "mcp.json",
    "packages/worker/mcp.json",
    ".windsurfrules",
    "sub/.windsurfrules",
    "packages/worker/CLAUDE.local.md",
    ".cursorrules",
    ".claude/commands/team/README.md",
    ".kiro/prompts/review.md",
    ".cursor/agents/verifier.md",
    ".cursor/commands/team/review.md",
    ".github/prompts/review.prompt.md",
    ".github/prompts/team/review.prompt.md",
    ".gemini/agents/auditor.md",
    ".windsurf/rules/style.md",
    ".windsurf/workflows/release.md",
    ".devin/rules/team/style.md",
    ".devin/workflows/release.md",
    ".devin/global_rules.md",
    "packages/worker/.kiro/agents/team/planner.md",
]

# Paths that must NOT be selected by the hook's `files:` regex.
UNRECOGNIZED_PATHS = [
    # These load only under a setting or without another file.
    ".windsurf/global_rules.md",
    ".gemini/system.md",
    ".claude/agent-memory/reviewer/MEMORY.md",
    ".claude/agent-memory-local/reviewer/MEMORY.md",
    ".claude/output-styles/terse.md",
    "README.md",
    "CHANGELOG.md",
    "docs/notes.md",
    "src/lintlang/cli.py",
    "agents.md",
    "AGENTS.txt",
    "AGENTS.override.md.bak",
    "AGENTS.override.md\n",
    "agents.override.md",
    ".github/instructions/foo.txt",
    # HARD NEGATIVE: the layout's documented spelling is `*.instructions.md`;
    # a plain Markdown file kept in that directory is not an instruction file.
    ".github/instructions/foo.md",
    ".github/instructions/README.md",
    ".github/instructions/.instructions.md",
    ".github/agents/reviewer.MD",
    ".github/agents/reviewer.md.bak",
    ".github/agents/.reviewer.agent.md",
    ".github/agents/team/.scratch/reviewer.agent.md",
    ".github/agent-backups/reviewer.agent.md",
    ".kiro/specs/review.md",
    ".kiro/Steering/review.md",
    ".Kiro/steering/review.md",
    ".kiro/steering/review.MD",
    ".kiro/steering/review.markdown",
    ".kiro/steering/.md",
    ".kiro/steering/nested//review.md",
    "packages//worker/.kiro/steering/review.md",
    ".claude/Rules/review.md",
    ".claude/rules/review.MD",
    ".claude/rules/team//review.md",
    ".cursor/rules/README.md",
    ".cursor/rules/style.md",
    ".cursor/rules/.mdc",
    "docs/page.MDC",
    ".mcp.json.bak",
    ".windsurfrules.old",
    "nested/.WindsurfRules",
    "pyproject.toml",
    "claude.local.md",
    ".claude/commands//review.md",
    ".claude/commands/review.md\n",
    ".claude/agent-memory/MEMORY.md",
    ".claude/settings.json",
    # The content of a subagent file decides whether Claude Code loads it.
    ".claude/agents/reviewer.md",
    ".github/prompts/README.md",
    ".github/prompts/.prompt.md",
    ".gemini/notes.md",
    ".windsurf/notes.md",
]


def test_precommit_and_discovery_select_the_same_instruction_files():
    # Compare both implementations to the expected set. A set diff names
    # every missing or extra path, even if both implementations drift together.
    pattern = re.compile(HOOKS[0]["files"])
    candidates = RECOGNIZED_PATHS + UNRECOGNIZED_PATHS
    assert {p for p in candidates if pattern.search(p)} == set(RECOGNIZED_PATHS)
    assert {p for p in candidates if is_recognized_instruction_path(p)} == set(RECOGNIZED_PATHS)


@pytest.mark.parametrize(("args", "status"), [
    ([], 0), (["--fail-on", "fail"], 1), (["docs/notes.md"], 0),
])
def test_hook_appends_selected_filenames_after_configured_arguments(tmp_path, args, status):
    """Replay pre-commit's entry + args + changed files offline, without installing hooks."""
    paths = {
        "AGENTS.md": "You are an agent. Keep trying until it works. Retry until success.",
        "CLAUDE.md": "Summarize the diff in one sentence.",
        ".github/instructions/review.instructions.md": "Review the diff.",
        ".cursor/rules/review.mdc": "Review changed code with the project conventions.",
        "README.md": "# Readme",
        "docs/notes.md": "Prose about the project.",
        ".github/instructions/notes.md": "Scratch notes.",
        ".cursor/rules/README.md": "Cursor notes.",
    }
    for name, content in paths.items():
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content + "\n", encoding="utf-8")

    hook = HOOKS[0]
    filenames = sorted(name for name in paths if re.search(hook["files"], name))
    assert filenames == [
        ".cursor/rules/review.mdc", ".github/instructions/review.instructions.md", "AGENTS.md", "CLAUDE.md",
    ]
    executable, *command = shlex.split(hook["entry"])
    assert executable == "lintlang"

    def scan(*options):
        completed = subprocess.run(
            [sys.executable, "-m", "lintlang", *command, *args, *filenames, *options],
            cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", check=False,
            env={**os.environ, "NO_COLOR": "1", "PYTHONPATH": str(REPO_ROOT / "src")},
        )
        assert completed.returncode == status, completed.stderr
        return completed.stdout

    output = scan()
    expected = set(filenames) | (paths.keys() & set(args))
    count = len(expected)
    assert "FAIL" in output and f"{count} of {count} inputs inspected" in output
    reports = json.loads(scan("--format", "json"))
    assert {Path(item["file"]).as_posix() for item in reports} == expected


def test_reference_docs_show_exercised_install_and_hook_paths(stable_version):
    reference = (REPO_ROOT / "llms-full.txt").read_text(encoding="utf-8")
    integration = (REPO_ROOT / "docs/integrations.md").read_text(encoding="utf-8")
    baseline = (REPO_ROOT / "docs/baselines.md").read_text(encoding="utf-8")
    github = (REPO_ROOT / "docs/github.md").read_text(encoding="utf-8")
    example = (REPO_ROOT / "examples/github-code-scanning.yml").read_text(encoding="utf-8")

    assert "uvx lintlang scan AGENTS.md" in reference
    assert "pipx install lintlang" in reference
    assert "pipx ensurepath" in reference
    assert "repo: https://github.com/hermes-labs-ai/lintlang" in integration
    assert f"rev: v{stable_version}" in integration
    assert "id: lintlang" in integration
    assert "args: [AGENTS.md, --fail-on, fail]" in integration
    assert "pre-commit install" in integration
    assert "pre-commit run lintlang" in integration
    action = f"hermes-labs-ai/lintlang@{LINTLANG_V0100_SHA} # v0.10.0"
    assert action in baseline and action in example

    # Preserve the immutable-pin guarantee added on main in POL-065.
    assert f"actions/checkout@{CHECKOUT_V7_SHA} # v7.0.1" in example
    for text in (reference, integration, baseline, github, example):
        # Protect every pin, including new examples and future moving tags.
        for pin in re.findall(r"(?:actions/checkout|hermes-labs-ai/lintlang)@([^\s`]+)", text):
            assert re.fullmatch(r"[0-9a-f]{40}", pin), pin
