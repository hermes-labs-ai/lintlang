"""Replay a Rulesync-generated TAKT machine check in a disposable repository."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

WORKFLOW = """\
name: lintlang-demo
personas:
  editor: Review the supplied agent instructions.
max_steps: 2
steps:
  - name: edit
    edit: true
    persona: editor
    instruction: Inspect the root AGENTS.md.
    rules:
      - condition: when(true)
        next: COMPLETE
"""
RUN_TAKT = (
    "takt", "--task", "Check agent instructions", "--workflow",
    ".takt/workflows/agent-instructions.yaml", "--provider", "mock",
)
CHECK_ID = "rulesync/lint-agent-instructions"


def run(command, repo, env, expected=0):
    result = subprocess.run(
        command, cwd=repo, env=env, capture_output=True, text=True, timeout=45
    )
    output = result.stdout + result.stderr
    if result.returncode != expected:
        raise RuntimeError(f"Expected exit {expected} from {command}, got {result.returncode}:\n{output}")
    return output


def check_attempt(repo, env, expected_status, expected_exit):
    before = set(repo.glob(".takt/runs/*/machine-checks/summary.json"))
    run(RUN_TAKT, repo, env, expected_exit)
    created = set(repo.glob(".takt/runs/*/machine-checks/summary.json")) - before
    if len(created) != 1:
        raise RuntimeError(f"Expected one new machine check summary, found {len(created)}")
    attempt, = json.loads(created.pop().read_text(encoding="utf-8"))["attempts"]
    actual = (attempt["check_id"], attempt["status"], attempt["attempt"])
    if actual != (CHECK_ID, expected_status, 1):
        raise RuntimeError(f"Unexpected TAKT attempt: {actual}")
    report, = json.loads((repo / attempt["stdout"]).read_text(encoding="utf-8"))
    findings = {finding["code"] for finding in report["structural_findings"]}
    expected_findings = {"H2"} if expected_status == "FAIL" else set()
    if (report["file"], report["verdict"], findings) != ("AGENTS.md", expected_status, expected_findings):
        raise RuntimeError(f"Unexpected LintLang result: {report}")
    print(f"TAKT exit {expected_exit}. Machine check {expected_status}. LintLang findings {sorted(findings)}.")


def main():
    source = Path(__file__).with_name("lint-agent-instructions.md")
    with tempfile.TemporaryDirectory(prefix="lintlang-rulesync-takt-") as directory:
        root = Path(directory)
        repo = root / "repo"
        takt_config_dir = root / "takt-config"
        scenario = root / "mock.json"
        checks = repo / ".rulesync" / "checks"
        workflows = repo / ".takt" / "workflows"
        for path in (checks, workflows, takt_config_dir):
            path.mkdir(parents=True)
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("GIT_", "TAKT_"))
        }
        env.update(
            TAKT_CONFIG_DIR=str(takt_config_dir),
            TAKT_MOCK_SCENARIO=str(scenario),
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
        )
        scenario.write_text('[{"content":"Editing step completed."}]\n', encoding="utf-8")
        (takt_config_dir / "config.yaml").write_text("provider: mock\nlanguage: en\n", encoding="utf-8")
        (checks / source.name).write_bytes(source.read_bytes())
        (repo / "rulesync.jsonc").write_text(
            '{"targets":["takt"],"features":["checks"]}\n', encoding="utf-8"
        )
        (workflows / "agent-instructions.yaml").write_text(WORKFLOW, encoding="utf-8")
        agent = repo / "AGENTS.md"
        agent.write_text("# Instructions\n\nRetry until it succeeds.\n", encoding="utf-8")
        run(("git", "init", "-q"), repo, env)
        run(("git", "add", "."), repo, env)
        run((
            "git", "-c", "user.name=Local Fixture", "-c", "user.email=fixture@example.invalid",
            "commit", "-qm", "Create fixture",
        ), repo, env)
        run(("rulesync", "generate"), repo, env)
        run(("rulesync", "generate", "--check"), repo, env)
        denied = run(RUN_TAKT, repo, env, expected=1)
        if "is disabled by default" not in denied or CHECK_ID not in denied:
            raise RuntimeError(f"Expected TAKT to reject the unapproved command:\n{denied}")
        print("TAKT exit 1. Project command execution disabled.")
        config = repo / ".takt" / "config.yaml"
        config.write_text(
            config.read_text(encoding="utf-8") + "workflow_machine_checks:\n  custom_scripts: true\n",
            encoding="utf-8",
        )
        run(("rulesync", "generate", "--check"), repo, env)
        check_attempt(repo, env, "FAIL", expected_exit=1)
        agent.write_text(
            "# Instructions\n\nRetry at most twice. Stop and report the failure after the second attempt.\n",
            encoding="utf-8",
        )
        check_attempt(repo, env, "PASS", expected_exit=0)


if __name__ == "__main__":
    main()
