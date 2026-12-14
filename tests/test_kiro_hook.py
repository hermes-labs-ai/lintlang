"""Exercise the Kiro event adapter with the real LintLang CLI."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
INTEGRATION = REPO / "integrations" / "kiro"
FIXTURE = REPO / "examples" / "real-world" / "skill-empty-description" / "fixtures"
SKILL = Path(".kiro/skills/release-notes-drafter/SKILL.md")

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Kiro adapter supports macOS and Linux")


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "test workspace"
    (root / SKILL.parent).mkdir(parents=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    scanner = bin_dir / "lintlang"
    run_main = f"import sys; sys.path.insert(0, {str(REPO / 'src')!r}); from lintlang.cli import main; sys.exit(main())"
    scanner.write_text(
        f"#!/bin/sh\nexec {shlex.quote(sys.executable)} -I -c {shlex.quote(run_main)} \"$@\"\n",
        encoding="utf-8",
    )
    scanner.chmod(0o700)
    return root, {**os.environ, "PATH": str(bin_dir)}


def run_hook(workspace, raw_path, event="PostFileSave"):
    root, env = workspace
    return subprocess.run(
        [sys.executable, "-I", INTEGRATION / "lintlang-hook.py"],
        cwd=root,
        env=env,
        input=json.dumps({"hook_event_name": event, "file_path": str(raw_path)}),
        text=True,
        capture_output=True,
        check=False,
        timeout=15,
    )


def test_kiro_manifest_scopes_both_events():
    config = json.loads((INTEGRATION / "lintlang.json").read_text(encoding="utf-8"))
    assert config["version"] == "v1"
    assert {hook["trigger"] for hook in config["hooks"]} == {"PostFileCreate", "PostFileSave"}
    for hook in config["hooks"]:
        matcher = re.compile(hook["matcher"])
        assert matcher.search(SKILL.as_posix())
        assert matcher.search("/scratch/test workspace/.kiro/steering/rules/build.md")
        assert not matcher.search(".kiro/skills/release-notes-drafter/references/release.md")
        assert not matcher.search(".kiro/specs/release/tasks.md")
        assert hook["action"]["command"] == "python3 -I .kiro/scripts/lintlang-hook.py"


def test_kiro_create_and_edit_expose_only_finding_metadata(workspace, tmp_path):
    root, _ = workspace
    marker = "unpublished synthetic instruction for hook output tests"
    broken = (FIXTURE / "broken" / "release-notes-drafter" / "SKILL.md").read_text(encoding="utf-8")
    (root / SKILL).write_text(broken + "\n" + marker + "\n", encoding="utf-8")
    report = run_hook(workspace, SKILL, "PostFileCreate")
    assert report.returncode == 0 and not report.stderr
    assert "LintLang FAIL. 1 finding. H1.1 (high at line 3)." in report.stdout
    assert marker not in report.stdout
    assert str(SKILL) not in report.stdout

    fixed = (FIXTURE / "fixed" / "release-notes-drafter" / "SKILL.md").read_bytes()
    (root / SKILL).write_bytes(fixed)
    link = tmp_path / "workspace alias"
    link.symlink_to(root, target_is_directory=True)
    report = run_hook(workspace, link / SKILL)
    assert report.returncode == 0 and not report.stderr
    assert report.stdout == "LintLang PASS. 0 findings.\n"


def test_kiro_skips_unrelated_paths_and_rejects_symlinks(workspace, tmp_path):
    root, _ = workspace
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "note.md").write_text("canary text", encoding="utf-8")
    (root / ".kiro" / "steering").symlink_to(outside, target_is_directory=True)

    for path in (outside / "note.md", ".kiro/specs/tasks.md", ".kiro/steering/../../notes.md"):
        report = run_hook(workspace, path)
        assert report.returncode == 0 and not report.stdout and not report.stderr

    report = run_hook(workspace, ".kiro/steering/note.md")
    assert report.returncode == 1 and not report.stdout
    assert "could not open" in report.stderr
    assert "canary text" not in report.stderr


def test_kiro_missing_cli_reports_setup_error(workspace):
    root, env = workspace
    (Path(env["PATH"]) / "lintlang").unlink()
    report = run_hook(workspace, root / SKILL)
    assert report.returncode == 1 and not report.stdout
    assert "Install LintLang 0.10.0 on Kiro's PATH" in report.stderr
