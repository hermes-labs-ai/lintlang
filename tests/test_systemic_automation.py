"""Contracts for the zero-touch automation assets."""

from __future__ import annotations

import importlib.util
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

import yaml

from lintlang.cli import main

REPO_ROOT = Path(__file__).resolve().parent.parent
PROOF_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "proof-benchmark.yml"
RELEASE_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "publish.yml"
RETIRED_RELEASE_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "release-sync.yml"
RELEASE_NOTES = REPO_ROOT / ".github" / "releases" / "v0.9.0.md"
CHANGELOG = REPO_ROOT / "CHANGELOG.md"
README = REPO_ROOT / "README.md"
GUIDE = REPO_ROOT / "docs/guide.md"
SYNC_SCRIPT = REPO_ROOT / "scripts" / "sync-version-docs.py"


def load_sync_script():
    spec = importlib.util.spec_from_file_location("sync_version_docs", SYNC_SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["sync_version_docs"] = module
    spec.loader.exec_module(module)
    return module


def project_version() -> str:
    text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
    assert match
    return match.group(1)


def test_proof_workflow_is_nightly_clean_timed_and_sarif_backed():
    text = PROOF_WORKFLOW.read_text(encoding="utf-8")
    workflow = yaml.safe_load(text)
    job = workflow["jobs"]["fail-fix-pass"]

    assert 'cron: "17 8 * * *"' in text
    assert "branches: [main]" in text
    assert job["timeout-minutes"] == 5
    checkout = next(step for step in job["steps"] if step.get("name") == "Clean clone")
    assert checkout["with"]["clean"] is True
    assert checkout["with"]["persist-credentials"] is False
    loop = next(step["run"] for step in job["steps"] if step.get("name") == "Run fail, fix, pass proof loop")
    assert "limit_seconds = 300.0" in loop
    assert '"fail.sarif"' in loop
    assert '"pass.sarif"' in loop
    assert '"--fail-on"' in loop
    assert '"fail"' in loop


def test_release_workflow_is_tag_driven_and_publishes_curated_release_once():
    text = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    workflow = yaml.safe_load(text)
    jobs = workflow["jobs"]

    assert 'tags:\n      - "v*"' in text
    assert "workflow_dispatch:" in text
    assert not RETIRED_RELEASE_WORKFLOW.exists()
    assert set(jobs) == {"build", "attest", "github-release", "publish"}
    assert all(
        job.get("permissions", {}).get("contents") != "write"
        for name, job in jobs.items()
        if name != "github-release"
    )
    build_run = "\n".join(str(step.get("run", "")) for step in jobs["build"]["steps"])
    release_run = "\n".join(str(step.get("run", "")) for step in jobs["github-release"]["steps"])
    assert "python -m build" in build_run
    assert "python -m twine check --strict dist/*" in build_run
    assert "scripts/sync-version-docs.py" in build_run
    assert "git merge-base --is-ancestor HEAD origin/main" in build_run
    assert "--check" in build_run
    assert "git push" not in text
    assert ".github/releases/${RELEASE_TAG}.md" in build_run
    assert "release-notes.md" in build_run
    assert "release-title.txt" in build_run
    uploads = [
        step
        for step in jobs["build"]["steps"]
        if step.get("uses", "").startswith("actions/upload-artifact@")
    ]
    assert {step["with"]["name"] for step in uploads} == {
        "release-distributions",
        "release-metadata",
    }
    assert all(step["with"]["overwrite"] is True for step in uploads)
    assert "--notes-file dist/release-notes.md" in release_run
    assert '--title "$release_title"' in release_run
    assert "--generate-notes" not in release_run
    assert "--draft=false" in release_run
    assert release_run.count("gh release create") == 1
    assert "dist/*.tar.gz" in release_run
    pypi = jobs["publish"]
    assert pypi["needs"] == ["build", "github-release"]
    assert pypi["environment"] == "pypi"
    assert pypi["permissions"] == {"actions": "read", "id-token": "write"}
    assert any(step.get("uses", "").startswith("pypa/gh-action-pypi-publish@") for step in pypi["steps"])
    action_steps = [
        step
        for job in jobs.values()
        for step in job.get("steps", [])
        if "uses" in step
    ]
    assert all(re.fullmatch(r"[^@]+@[0-9a-f]{40}", step["uses"]) for step in action_steps)


def test_curated_release_notes_match_the_090_public_contract():
    notes = RELEASE_NOTES.read_text(encoding="utf-8")

    assert notes.startswith(
        "# LintLang v0.9.0 — Descriptions are screened, and path flags are judged in context\n"
    )
    assert "uvx --from lintlang==0.9.0 lintlang scan ." in notes
    assert "No LLM calls during scanning" in notes
    assert "v0.8.4...v0.9.0" in notes
    assert "7 of 7 are genuine" in notes
    assert "1,405 tools" in notes
    assert "matched no eligible input" in notes


def test_changelog_keeps_the_encoding_guard_claim_bounded():
    release_section = CHANGELOG.read_text(encoding="utf-8").split("## [0.8.2]", 1)[0]

    assert "Common ASCII-heavy, NUL-dense BOM-less UTF-16 and UTF-32 inputs" in release_section
    assert "bounded 8 KiB prefix" in release_section
    assert "20% or greater NUL" in release_section
    assert "not universal wide-encoding detection" in release_section
    assert "/pull/180" in release_section
    assert release_section.count("[@Soham-o](https://github.com/Soham-o)") == 2
    assert "[@yunaremaia](https://github.com/yunaremaia)" in release_section
    assert "BOM-less UTF-16 and UTF-32 input can no longer" not in release_section


def test_guide_ci_history_claim_stays_within_the_verified_tag_range():
    readme = README.read_text(encoding="utf-8")
    guide = GUIDE.read_text(encoding="utf-8")

    unbounded = "Every tagged release points at a commit with a passing CI run"
    assert unbounded not in readme
    assert unbounded not in guide
    assert (
        "Every tagged release from v0.3.1 through v0.8.2 points at a commit "
        "with a passing CI run"
    ) in guide


def test_repository_docs_are_already_version_synced():
    result = subprocess.run(
        [
            sys.executable,
            str(SYNC_SCRIPT),
            "--version",
            project_version(),
            "--root",
            str(REPO_ROOT),
            "--check",
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout


def test_rc_sync_isolated_from_stable_install_and_rollback_commands(tmp_path):
    sync = load_sync_script()
    rc = "1.0.0rc1"
    package = Path("pyproject.toml")
    notes = Path(f".github/releases/v{rc}.md")
    trial = Path("docs/rc1.md")
    install = "python -m pip install lintlang==0.10.0\n"
    surfaces = {
        package: '[project]\nname = "lintlang"\nversion = "0.10.0"\n',
        notes: "# LintLang v0.10.0 — Test\n" + install,
        trial: f"python -m pip install lintlang=={rc}\n" + install,
        Path("docs/guide.md"): "gh skill install hermes-labs-ai/lintlang lintlang --pin v0.10.0\n",
        Path("gemini-extension.json"): '{\n  "version": "0.10.0"\n}\n',
        sync.PORTABLE_SKILL: install,
        **dict.fromkeys(sync.SKILL_COPIES, install),
    }
    for name, text in surfaces.items():
        (tmp_path / name).parent.mkdir(exist_ok=True, parents=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    args = ["--version", rc, "--root", str(tmp_path)]
    assert sync.main(args) == sync.main([*args, "--check"]) == 0
    for name, text in surfaces.items():
        expected = text.replace("0.10.0", rc, 1) if name in (package, notes) else text
        assert (tmp_path / name).read_text(encoding="utf-8") == expected
    assert sync.synchronized_release_surface(trial, surfaces[trial], "1.0.0") == surfaces[trial]
    (tmp_path / "CHANGELOG.md").write_text("## [0.10.0] - 2026-12-13\n", encoding="utf-8")
    assert sync.main([*args, "--check"]) == 0
    plugin = tmp_path / "gemini-extension.json"
    plugin.write_text(plugin.read_text().replace("0.10.0", rc), encoding="utf-8")
    assert sync.main([*args, "--check"]) == 1
    assert sync.main(args) == 0
    assert rc in plugin.read_text()


def test_version_sync_does_not_rewrite_unrelated_historical_pins():
    sync = load_sync_script()
    text = (
        "LINTLANG v0.4.1\n"
        "Excerpt from `lintlang 0.4.1`\n"
        "uses: hermes-labs-ai/lintlang@v0.4.1\n"
        "rev: v0.4.1\n"
        "An ecosystem example pins lintlang==0.3.1.\n"
    )
    updated = sync.synchronized(text, "0.5.0")

    assert "LINTLANG v0.5.0" in updated
    assert "`lintlang 0.5.0`" in updated
    assert "lintlang@v0.5.0" in updated
    assert "rev: v0.5.0" in updated
    assert "lintlang==0.3.1" in updated


def test_version_sync_updates_known_current_surfaces_and_preserves_held_pins():
    sync = load_sync_script()

    current = sync.synchronized_release_surface(
        Path("integrations/claude-code/README.md"),
        "uvx --from lintlang==0.8.3 lintlang --version\nversion 0.8.3 or newer\n",
        "0.8.4",
    )
    held = sync.synchronized_release_surface(
        Path("integrations/devcontainer/src/lintlang/README.md"),
        "The intentionally held package is lintlang==0.7.0.\n",
        "0.8.4",
    )
    evidence = sync.synchronized_release_surface(
        Path("docs/integrations.md"),
        "Use `uvx --from lintlang==0.8.3`. Public evidence pins `lintlang==0.3.1`.\n",
        "0.8.4",
    )

    assert "lintlang==0.8.4" in current
    assert "version 0.8.4 or newer" in current
    assert held == "The intentionally held package is lintlang==0.7.0.\n"
    assert evidence == (
        "Use `uvx --from lintlang==0.8.4`. Public evidence pins `lintlang==0.3.1`.\n"
    )


def test_managed_files_state_the_current_version_in_prose_pins(stable_version):
    """Prose next to a pin must name the same version as the pin.

    At the 0.8.4 bump the sync updated the machine-readable pins but left
    the sentences explaining them at 0.8.3 ("Keep the `==0.8.3` pin" under a
    `lintlang==0.8.4` command, a "0.8.3 or newer" acceptance floor under a
    hook whose minimum version had moved). The sync patterns now cover
    these shapes in the managed files; this test is the tripwire if a new
    prose shape drifts.
    """
    sync = load_sync_script()
    current = stable_version
    shapes = (
        re.compile(r"==(\d+\.\d+\.\d+)"),
        re.compile(r"(\d+\.\d+\.\d+)\s+or newer"),
        re.compile(r"differ from\s+(\d+\.\d+\.\d+)"),
        re.compile(r"current\s+(\d+\.\d+\.\d+)\s+package"),
    )
    stale = []
    for relative in sorted(sync.CURRENT_PIN_FILES):
        path = REPO_ROOT / relative
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for shape in shapes:
            for found in shape.findall(text):
                if found != current:
                    stale.append(f"{relative}: prose states {found}, current is {current}")
    assert stale == []


def test_version_sync_checks_the_tag_specific_release_notes(tmp_path):
    sync = load_sync_script()
    notes = tmp_path / ".github" / "releases" / "v0.8.4.md"
    notes.parent.mkdir(parents=True)
    notes.write_text(
        "# LintLang v0.8.3\n\n`uvx --from lintlang==0.8.3 lintlang scan .`\n",
        encoding="utf-8",
    )

    assert notes in sync.release_surfaces(tmp_path, "0.8.4")
    assert sync.main(["--version", "0.8.4", "--root", str(tmp_path), "--check"]) == 1
    assert sync.main(["--version", "0.8.4", "--root", str(tmp_path)]) == 0
    assert notes.read_text(encoding="utf-8") == (
        "# LintLang v0.8.4\n\n`uvx --from lintlang==0.8.4 lintlang scan .`\n"
    )


def test_portable_skill_installs_match_even_when_a_bundle_wins_discovery():
    primary = (REPO_ROOT / "skills/lintlang/SKILL.md").read_bytes()
    sync = load_sync_script()
    discovered = {
        path.relative_to(REPO_ROOT)
        for root in (".agents", "integrations")
        for path in (REPO_ROOT / root).rglob("lintlang/SKILL.md")
    }
    assert discovered == sync.SKILL_COPIES
    for copy in discovered:
        assert (REPO_ROOT / copy).read_bytes() == primary, copy


def test_portable_skill_rules_survive_sync(tmp_path, monkeypatch, capsys):
    # A sync can faithfully copy a deletion into every installation.
    sync = load_sync_script()
    paths = [sync.PORTABLE_SKILL, *sorted(sync.SKILL_COPIES)]
    prompt = "Keep private prompt text out of command arguments, shell history, and persistent files."
    draft = "Keep all links and free text from the scan out of the draft."
    args = [
        "scan", "--independent-roots", *(path.parent.as_posix() for path in paths),
        "--repeated-directives", "--require-directive", prompt, "--require-directive", draft,
        "--fail-on", "review", "--format", "json",
    ]
    guide = (REPO_ROOT / "docs/github.md").read_text(encoding="utf-8")
    section = guide.split("### Check each installed copy of a skill", 1)[1]
    command = section.split("```bash", 1)[1].split("```", 1)[0]
    assert shlex.split(command.replace("\\\n", " ")) == ["lintlang", *args]

    def check(missing):
        assert main(args) == int(bool(missing))
        rows = json.loads(capsys.readouterr().out)
        assert sorted(Path(row["file"]) for row in rows) == sorted(paths)
        assert all(row["verdict"] == ("REVIEW" if Path(row["file"]) in missing else "PASS") for row in rows)
        findings = [(Path(row["file"]), f["code"]) for row in rows for f in row["structural_findings"]]
        assert sorted(findings) == sorted((path, "O4") for path in missing)

    monkeypatch.chdir(REPO_ROOT)
    check([])
    monkeypatch.chdir(tmp_path)
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((REPO_ROOT / path).read_bytes())
    primary = sync.PORTABLE_SKILL
    original = primary.read_bytes()
    without_draft = original.replace(draft.encode(), b"")
    primary.write_bytes(without_draft)
    check([primary])
    # Quoting the rule in a sample must not restore coverage.
    sample = f"```text <!-- sample -->\n{draft}\n```"
    primary.write_bytes(original.replace(draft.encode(), sample.encode()))
    check([primary])
    for path in paths:
        path.write_bytes(without_draft)
    check(paths)


def test_version_sync_refreshes_sparse_and_bundled_skills(tmp_path):
    sync = load_sync_script()
    primary = tmp_path / sync.PORTABLE_SKILL
    copies = [
        tmp_path / ".agents/skills/lintlang/SKILL.md",
        tmp_path / "integrations/deepseek-harness/skills/lintlang/SKILL.md",
    ]
    primary.parent.mkdir(parents=True)
    primary.write_text(
        "Use `uvx --from lintlang==0.9.0`. See hermes-labs-ai/lintlang/blob/v0.9.0/src/lintlang/scanner.py.\n",
        encoding="utf-8",
    )
    for copy in copies:
        copy.parent.mkdir(parents=True)
        copy.write_text("Outdated install instructions.\n", encoding="utf-8")
    arguments = ["--version", "0.10.0", "--root", str(tmp_path)]

    assert sync.main([*arguments, "--check"]) == 1
    for copy in copies:
        assert copy.read_text(encoding="utf-8") == "Outdated install instructions.\n"
    assert sync.main(arguments) == 0
    assert "lintlang==0.10.0" in primary.read_text(encoding="utf-8")
    assert "/blob/v0.10.0/" in primary.read_text(encoding="utf-8")
    for copy in copies:
        assert copy.read_bytes() == primary.read_bytes()
    assert sync.main([*arguments, "--check"]) == 0


def test_version_sync_updates_versions_of_record_without_touching_other_fields():
    sync = load_sync_script()

    pyproject = sync.synchronized_release_surface(
        Path("pyproject.toml"),
        '[project]\nname = "lintlang"\nversion = "0.8.3"\n\n[tool.example]\nversion = "1.2.3"\n',
        "0.8.4",
    )
    metadata = sync.synchronized_release_surface(
        Path("codemeta.json"),
        '{\n  "version": "0.8.3",\n  "url": "https://pypi.org/project/lintlang/0.8.3/"\n}\n',
        "0.8.4",
    )

    assert 'version = "0.8.4"' in pyproject
    assert 'version = "1.2.3"' in pyproject
    assert '"version": "0.8.4"' in metadata
    assert "/lintlang/0.8.4/" in metadata


def test_core_sync_preserves_other_packages_and_host_contracts():
    sync = load_sync_script()
    text = "Install lintlang==0.9.1 with PyYAML==6.0.3. Keep the `==0.9.1` pin."
    assert sync.synchronized_release_surface(Path("integrations/herdr/README.md"), text, "0.10.0") == (
        "Install lintlang==0.10.0 with PyYAML==6.0.3. Keep the `==0.10.0` pin."
    )
    for path in ("package.json", "integrations/vscode/package.json", "integrations/opencode/v2/index.js"):
        assert Path(path) not in sync.CURRENT_PIN_FILES | sync.JSON_VERSION_FILES
    assert sync.synchronized_release_surface(
        Path("integrations/opencode/README.md"), "Stable from `0.9.0` through `1.x`.", "0.10.0"
    ) == "Stable from `0.9.0` through `1.x`."


def test_core_sync_respects_host_specific_install_sections():
    sync = load_sync_script()
    path = Path("docs/integrations.md")
    text = (REPO_ROOT / path).read_text(encoding="utf-8")
    updated = sync.synchronized_release_surface(path, text, "9.8.7")
    def section(doc, heading):
        return doc.split(f"\n## {heading}\n", 1)[1].split("\n## ", 1)[0]

    for heading in ("Pi", "Hermes Agent", "QwenPaw"):
        assert "uvx --from lintlang==" in section(text, heading)
        assert section(updated, heading) == section(text, heading)
    assert "uvx --from lintlang==9.8.7 lintlang scan --format json -- .cursor/" in updated


def test_release_instructions_follow_matching_source_tags():
    sync = load_sync_script()
    for filename, target in (
        ("skills/lintlang/SKILL.md", "src/lintlang/scanner.py"),
        ("llms.txt", "integrations/opencode/README.md"),
        ("mega-linter-plugin-lintlang/README.md", "mega-linter-plugin-lintlang/native/"),
    ):
        path = Path(filename)
        text = (REPO_ROOT / path).read_text(encoding="utf-8")
        updated = sync.synchronized_release_surface(path, text, "9.8.7")
        assert f"/v9.8.7/{target}" in updated
        assert "lintlang==9.8.7" in updated
        assert sync.synchronized_release_surface(path, updated, "9.8.7") == updated


def test_guide_sync_only_advances_the_codex_skill(tmp_path):
    sync = load_sync_script()
    source = GUIDE.read_text(encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/guide.md").write_text(source, encoding="utf-8")
    assert sync.main(["--version", "9.8.7", "--root", str(tmp_path)]) == 0
    updated = (tmp_path / "docs/guide.md").read_text(encoding="utf-8")
    assert "lintlang --pin v9.8.7 --agent codex" in updated
    assert updated == re.sub(
        r"(gh skill install hermes-labs-ai/lintlang lintlang --pin v)[0-9.]+(?= --agent codex)",
        r"\g<1>9.8.7",
        source,
        count=1,
    )
