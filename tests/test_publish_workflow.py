"""Release workflow and tag/package coherence contracts."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from tests.shell_helpers import bash

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "publish.yml"
CI_WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "ci.yml"
VERIFY_SCRIPT = REPO_ROOT / "scripts" / "verify_release_tag.py"
CHECKOUT_V7_SHA = "3d3c42e5aac5ba805825da76410c181273ba90b1"
UPLOAD_ARTIFACT_V7_SHA = "043fb46d1a93c77aae656e7c1c64a875d1fc6a0a"
DOWNLOAD_ARTIFACT_V8_SHA = "3e5f45b2cfb9172054b4087a40e8e0b5a5461e7c"


def test_release_tag_verifier_accepts_only_matching_v_prefixed_version(tmp_path):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nname = "example"\nversion = "0.4.0"\n', encoding="utf-8")

    matching = subprocess.run(
        [sys.executable, str(VERIFY_SCRIPT), "--tag", "v0.4.0", "--pyproject", str(pyproject)],
        text=True, encoding="utf-8",
        capture_output=True,
        check=False,
    )
    unprefixed = subprocess.run(
        [sys.executable, str(VERIFY_SCRIPT), "--tag", "0.4.0", "--pyproject", str(pyproject)],
        text=True, encoding="utf-8",
        capture_output=True,
        check=False,
    )
    mismatched = subprocess.run(
        [sys.executable, str(VERIFY_SCRIPT), "--tag", "v0.3.8", "--pyproject", str(pyproject)],
        text=True, encoding="utf-8",
        capture_output=True,
        check=False,
    )

    assert matching.returncode == 0
    assert matching.stdout.strip() == "release tag v0.4.0 matches package version 0.4.0"
    assert unprefixed.returncode == 1
    assert mismatched.returncode == 1


def test_publish_workflow_builds_checked_out_release_tag_with_immutable_actions():
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    triggers = workflow[True]
    assert triggers["push"] == {"tags": ["v*"]}
    inputs = triggers["workflow_dispatch"]["inputs"]
    assert inputs["tag"]["required"] is True
    assert set(workflow["jobs"]) == {"build", "attest", "github-release", "publish"}
    build = workflow["jobs"]["build"]
    attest = workflow["jobs"]["attest"]
    github_release = workflow["jobs"]["github-release"]
    publish = workflow["jobs"]["publish"]
    assert build["permissions"] == {"contents": "read"}
    release_tag = "${{ inputs.tag || github.ref_name }}"
    assert build["env"] == {"RELEASE_TAG": release_tag}
    assert "environment" not in build
    assert attest["needs"] == "build"
    assert attest["permissions"] == {
        "actions": "read", "contents": "read", "id-token": "write", "attestations": "write"
    }
    assert github_release["needs"] == ["build", "attest"]
    assert github_release["permissions"] == {"contents": "write", "actions": "read"}
    assert publish["needs"] == ["build", "github-release"]
    assert publish["environment"] == "pypi"
    assert publish["permissions"] == {"actions": "read", "id-token": "write"}
    steps = build["steps"]
    action_steps = [
        step
        for job in (build, attest, github_release, publish)
        for step in job["steps"]
        if "uses" in step
    ]
    assert action_steps
    assert all(re.fullmatch(r"[^@]+@[0-9a-f]{40}", step["uses"]) for step in action_steps)
    checkout = next(step for step in action_steps if step["uses"].startswith("actions/checkout@"))
    assert checkout["uses"] == f"actions/checkout@{CHECKOUT_V7_SHA}"
    assert steps.index(checkout) < steps.index(verify := next(
        step for step in steps if step.get("name") == "Verify tag and documentation parity"
    ))
    assert checkout["with"] == {
        "ref": f"refs/tags/{release_tag}",
        "fetch-depth": 0,
        "persist-credentials": False,
    }
    assert "env" not in verify
    assert "scripts/verify_release_tag.py" in verify["run"]
    assert "scripts/sync-version-docs.py" in verify["run"]
    assert "--check" in verify["run"]
    assert 'test "$(git rev-parse HEAD)" = "$(git rev-parse "$GITHUB_SHA^{commit}")"' in verify["run"]
    assert '[[ "$GITHUB_REF" != "refs/tags/$RELEASE_TAG" ]]' in steps[0]["run"]
    assert "git merge-base --is-ancestor HEAD origin/main" in verify["run"]
    build_run = next(step["run"] for step in steps if step.get("name") == "Build package distributions")
    assert 'SOURCE_DATE_EPOCH="$(git show -s --format=%ct HEAD)"' in build_run
    assert "python -m build --no-isolation" in build_run
    install = next(step["run"] for step in steps if step.get("name") == "Install build tools")
    assert "--require-hashes --only-binary=:all: -r .github/release-tools.txt" in install
    assert any(step.get("run") == "python -m twine check --strict dist/*" for step in steps)

    uploads = [
        step for step in build["steps"] if step.get("uses", "").startswith("actions/upload-artifact@")
    ]
    assert len(uploads) == 2
    assert {step["with"]["name"] for step in uploads} == {
        "release-distributions",
        "release-metadata",
    }
    assert all(step["uses"] == f"actions/upload-artifact@{UPLOAD_ARTIFACT_V7_SHA}" for step in uploads)
    assert all(step["with"]["overwrite"] is True for step in uploads)

    downloads = [
        step
        for job in (attest, github_release, publish)
        for step in job["steps"]
        if step.get("uses", "").startswith("actions/download-artifact@")
    ]
    assert len(downloads) == 4
    assert all(download["uses"] == f"actions/download-artifact@{DOWNLOAD_ARTIFACT_V8_SHA}" for download in downloads)
    ids = [download["with"]["artifact-ids"] for download in downloads]
    assert ids.count(r"${{ needs.build.outputs.distributions }}") == 3
    assert ids.count(r"${{ needs.build.outputs.metadata }}") == 1
    attestation = next(step for step in action_steps if step["uses"].startswith("actions/attest@"))
    assert attestation["with"]["subject-path"].splitlines() == ["dist/*.whl", "dist/*.tar.gz"]

    release_run = next(
        step["run"] for step in github_release["steps"] if step.get("name") == "Publish GitHub Release with curated notes"
    )
    assert "--notes-file dist/release-notes.md" in release_run
    assert "--generate-notes" not in release_run
    assert "--clobber" not in release_run
    assert "--draft=false" in release_run
    assert "dist/*.whl dist/*.tar.gz" in release_run


@pytest.mark.parametrize(
    ("draft", "wheel_matches", "sdist_present", "expected_exit", "expected_commands"),
    [
        (False, True, True, 0, ["view"]),
        (False, False, True, 1, ["view"]),
        (False, True, False, 1, ["view"]),
        (True, True, False, 0, ["view", "upload", "edit"]),
        (True, False, False, 1, ["view"]),
    ],
)
def test_release_checks_existing_asset_digests_before_writing(
    tmp_path, draft, wheel_matches, sdist_present, expected_exit, expected_commands
):
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    run = next(
        step["run"]
        for step in workflow["jobs"]["github-release"]["steps"]
        if step.get("name") == "Publish GitHub Release with curated notes"
    )
    dist = tmp_path / "dist"
    dist.mkdir()
    wheel = dist / "lintlang-0.4.0-py3-none-any.whl"
    sdist = dist / "lintlang-0.4.0.tar.gz"
    wheel.write_bytes(b"synthetic wheel bytes")
    sdist.write_bytes(b"synthetic sdist bytes")
    (dist / "release-title.txt").write_text("Release title")
    (dist / "release-notes.md").write_text("Release notes")

    wheel_digest = hashlib.sha256(wheel.read_bytes() if wheel_matches else b"other wheel").hexdigest()
    assets = [{"name": wheel.name, "digest": f"sha256:{wheel_digest}"}]
    if sdist_present:
        assets.append({"name": sdist.name, "digest": f"sha256:{hashlib.sha256(sdist.read_bytes()).hexdigest()}"})
    # Intercept every gh invocation in the shell, regardless of PATH or platform.
    fake_gh = (
        'gh() { printf "%s\\n" "$2" >> "$GH_COMMANDS"; '
        'if [[ "$2" == view ]]; then printf "%s\\n" "$GH_RESPONSE"; fi; }\n'
    )
    commands = tmp_path / "commands"
    completed = subprocess.run(
        [bash(), "-e", "-o", "pipefail", "-c", fake_gh + run],
        cwd=tmp_path,
        env={
            **os.environ,
            "GH_COMMANDS": commands.as_posix(),
            "GH_RESPONSE": json.dumps({"assets": assets, "isDraft": draft}),
            "RELEASE_TAG": "v0.4.0",
            "GITHUB_REPOSITORY": "example/example",
        },
        capture_output=True,
        text=True, encoding="utf-8",
        check=False,
    )
    assert completed.returncode == expected_exit, completed.stderr
    assert commands.read_text().splitlines() == expected_commands


def test_ci_workflow_uses_immutable_checkout_v7():
    workflow = yaml.safe_load(CI_WORKFLOW_PATH.read_text(encoding="utf-8"))
    checkout_steps = [
        step
        for job in workflow["jobs"].values()
        for step in job["steps"]
        if step.get("uses", "").startswith("actions/checkout@")
    ]

    assert len(checkout_steps) == 4
    assert all(step["uses"] == f"actions/checkout@{CHECKOUT_V7_SHA}" for step in checkout_steps)
