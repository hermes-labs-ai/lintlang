"""Release workflow and tag/package coherence contracts."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest
import yaml
from scripts.verify_release_tag import main as verify_release_tag

from tests.shell_helpers import bash

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "publish.yml"
CI_WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "ci.yml"
CHECKOUT_V7_SHA = "3d3c42e5aac5ba805825da76410c181273ba90b1"
UPLOAD_ARTIFACT_V7_SHA = "043fb46d1a93c77aae656e7c1c64a875d1fc6a0a"
DOWNLOAD_ARTIFACT_V8_SHA = "3e5f45b2cfb9172054b4087a40e8e0b5a5461e7c"


def _verify(tmp_path, version, tag, *args):
    project = tmp_path / "pyproject.toml"
    project.write_text(f'[project]\nname = "lintlang"\nversion = "{version}"\n', encoding="utf-8")
    return verify_release_tag(["--tag", tag, "--pyproject", str(project), *args])


def test_release_tag_requires_exact_prefix_and_canonical_channel(tmp_path):
    for version in ("0.4.0", "1.0.0rc1", "10.22.44rc10"):
        assert _verify(tmp_path, version, f"v{version}") == 0
    for version in ("1.0", "1.0.0-rc1", "1.0.0rc0", "1.0.0rc01", "01.0.0", "1.0.0RC1", "1.0.0+local", "1.0.0.dev1"):
        assert _verify(tmp_path, version, f"v{version}") == 1, version
    for tag in ("1.0.0rc1", "v1.0.0", "v1.0.0rc2"):
        assert _verify(tmp_path, "1.0.0rc1", tag) == 1, tag


def test_release_tag_checks_inside_both_distributions_and_rejects_extras(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    args = (tmp_path, "1.0.0rc1", "v1.0.0rc1", "--dist", str(dist))
    for wheel, sdist in (("1.0.0", "1.0.0rc1"), ("1.0.0rc1", "1.0.0"), ("1.0.0rc1", "1.0.0rc1")):
        with zipfile.ZipFile(dist / "lintlang-1.0.0rc1-py3-none-any.whl", "w") as archive:
            archive.writestr("lintlang-1.0.0rc1.dist-info/METADATA", f"Name: lintlang\nVersion: {wheel}\n")
        with tarfile.open(dist / "lintlang-1.0.0rc1.tar.gz", "w:gz") as archive:
            data = f"Name: lintlang\nVersion: {sdist}\n".encode()
            info = tarfile.TarInfo("lintlang-1.0.0rc1/PKG-INFO")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        assert _verify(*args) == (0 if wheel == sdist else 1)
    (dist / "lintlang-1.0.0.tar.gz").touch()
    assert _verify(*args) == 1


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
    assert build_run.index("python -m build --no-isolation") < build_run.index(
        'scripts/verify_release_tag.py --tag "$RELEASE_TAG" --dist dist'
    )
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
    ("version", "scenario", "success", "writes"),
    [
        ("0.4.0", "new", True, ["create"]),
        ("0.4.0", "draft", True, ["upload", "edit"]),
        ("0.4.0", "wrong-channel", False, []),
        ("1.0.0rc1", "new", True, ["create"]),
        ("1.0.0rc1", "published", True, []),
        ("1.0.0rc1", "missing", False, []),
        ("1.0.0rc1", "mismatch", False, []),
        ("1.0.0rc1", "draft", True, ["upload", "edit"]),
        ("1.0.0rc1", "draft-mismatch", False, []),
        ("1.0.0rc1", "draft-no-digest", False, []),
        ("1.0.0rc1", "draft-extra", False, []),
        ("1.0.0rc1", "published-extra", False, []),
        ("1.0.0rc1", "wrong-channel", False, []),
        ("1.0.0rc1", "draft-wrong-channel", False, []),
        ("1.0.0rc1", "ambiguous", False, []),
        ("1.0.0rc1", "lookup-failed", False, []),
        ("1.0.0rc1", "lookup-malformed", False, []),
        ("1.0.0rc1", "readback-stable", False, ["create"]),
        ("1.0.0rc1", "readback-missing", False, ["create"]),
        ("1.0.0rc1", "readback-draft", False, ["create"]),
    ],
)
def test_release_create_resume_and_refuse(tmp_path, version, scenario, success, writes):
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    run = next(
        step["run"]
        for step in workflow["jobs"]["github-release"]["steps"]
        if step.get("name") == "Publish GitHub Release with curated notes"
    )
    dist = tmp_path / "dist"
    dist.mkdir()
    tag = f"v{version}"
    rc = "rc" in version
    (dist / "release-title.txt").write_text(f"LintLang {tag} test")
    (dist / "release-notes.md").write_text("Release notes")
    assets = []
    for suffix in ("-py3-none-any.whl", ".tar.gz"):
        path = dist / f"lintlang-{version}{suffix}"
        path.write_bytes(suffix.encode())
        assets.append({"name": path.name, "digest": f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"})
    published = {"tag_name": tag, "prerelease": rc, "draft": False, "assets": assets}
    draft = dict(published, draft=True, assets=assets[:1])
    bad_wheel = dict(assets[0], digest="sha256:other")
    extra = dict(assets[0], name="lintlang-1.0.0-py3-none-any.whl")
    releases = {
        "new": [],
        "published": [published],
        "missing": [dict(published, assets=assets[:1])],
        "mismatch": [dict(published, assets=[bad_wheel, assets[1]])],
        "draft": [draft],
        "draft-mismatch": [dict(draft, assets=[bad_wheel])],
        "draft-no-digest": [dict(draft, assets=[dict(assets[0], digest="")])],
        "draft-extra": [dict(draft, assets=[assets[0], extra])],
        "published-extra": [dict(published, assets=[*assets, extra])],
        "wrong-channel": [dict(published, prerelease=not rc)],
        "draft-wrong-channel": [dict(draft, prerelease=not rc)],
        "ambiguous": [draft, published],
        "lookup-failed": [],
        "lookup-malformed": [{}],
    }
    readbacks = {
        "readback-stable": dict(published, prerelease=False),
        "readback-missing": dict(published, assets=assets[:1]),
        "readback-draft": dict(published, draft=True),
    }
    initial = [] if scenario in readbacks else releases[scenario]

    # Exercise the real shell and jq against two API pages without calling GitHub.
    fake_gh = r"""
    gh() {
      case "$1 $2" in
        "api --paginate")
          printf '%s\n' '[{"tag_name":"v0.3.0"}]' "$PAGES"
          return "$LOOKUP_STATUS" ;;
        "api repos/example/example/releases/tags/$RELEASE_TAG")
          printf '%s\n' "$READBACK" ;;
        "release "*)
          printf '%s\n' "$*" >> commands ;;
        *) exit 99 ;;
      esac
    }
    """
    commands = tmp_path / "commands"
    commands.touch()
    completed = subprocess.run(
        [bash(), "-e", "-o", "pipefail", "-c", fake_gh + run],
        cwd=tmp_path,
        env={
            **os.environ,
            "PAGES": json.dumps(initial),
            "READBACK": json.dumps(readbacks.get(scenario, published)),
            "LOOKUP_STATUS": "1" if scenario == "lookup-failed" else "0",
            "RELEASE_TAG": tag,
            "GITHUB_REPOSITORY": "example/example",
        },
        capture_output=True,
        text=True, encoding="utf-8",
        check=False,
    )
    assert (completed.returncode == 0) is success, completed.stderr
    calls = [line.split() for line in commands.read_text().splitlines()]
    assert [call[1] for call in calls] == writes
    for call in calls:
        assert call[2] == tag
        if call[1] == "upload":
            assert call[3:] == [f"dist/lintlang-{version}.tar.gz", "--repo", "example/example"]
        else:
            assert ("--verify-tag" if call[1] == "create" else "--draft=false") in call
            assert ("--prerelease" in call) is rc
            assert ("--latest=false" in call) is rc
            assert "--latest" not in call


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
