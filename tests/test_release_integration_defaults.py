"""Keep release integration defaults aligned with published artifacts."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACTION_SHA = "cdc8a88c1fb212a5384728ab0a2f5e4ca74107c9"
FEATURE_PACKAGE_VERSION = "0.9.0"
FEATURE = ROOT / "integrations/devcontainer"


def test_release_integration_defaults_do_not_regress():
    feature = json.loads((FEATURE / "src/lintlang/devcontainer-feature.json").read_text())
    installer = (FEATURE / "src/lintlang/install.sh").read_text()
    feature_readme = (FEATURE / "src/lintlang/README.md").read_text()
    feature_test = (FEATURE / "test/lintlang/test.sh").read_text()

    assert feature["version"] == "1.1.0"
    assert feature["options"]["version"]["default"] == FEATURE_PACKAGE_VERSION
    assert f"VERSION:-{FEATURE_PACKAGE_VERSION}" in installer
    assert f"The default package pin is LintLang `{FEATURE_PACKAGE_VERSION}`." in feature_readme
    assert f"LINTLANG_EXPECTED_VERSION:-{FEATURE_PACKAGE_VERSION}" in feature_test


def test_every_copyable_action_pin_matches_the_maintained_release():
    expected = f"uses: hermes-labs-ai/lintlang@{ACTION_SHA} # v0.10.0"
    for path, count in {
        "src/lintlang/github_init.py": 2,
        ".github/workflows/lintlang.yml": 1,
        ".github/workflows/lintlang-advisory.yml": 1,
        ".github/workflows/shared/lintlang.md": 1,
        "examples/github-code-scanning.yml": 1,
        "docs/github.md": 2,
        "docs/baselines.md": 1,
    }.items():
        lines = (ROOT / path).read_text(encoding="utf-8").splitlines()
        pins = [
            line.strip().removeprefix("- ")
            for line in lines
            if "uses: hermes-labs-ai/lintlang@" in line
        ]
        assert pins == [expected] * count, path


def test_codespaces_configuration_uses_the_published_feature_example():
    codespaces = json.loads((ROOT / ".devcontainer/lintlang/devcontainer.json").read_text())
    example = json.loads(
        (FEATURE / "examples/published-feature/.devcontainer/devcontainer.json").read_text()
    )

    archive = (
        "https://github.com/hermes-labs-ai/lintlang/releases/download/"
        "devcontainer-v1.1.0/devcontainer-feature-lintlang.tgz"
    )
    # A matching pair alone could silently fall back to the Feature's older default.
    assert example["features"] == {archive: {"version": "0.10.0"}}
    for key in ("features", "image", "remoteUser"):
        assert codespaces[key] == example[key]


def test_woodpecker_instructions_match_the_verified_catalog_image():
    import re

    image = re.compile(r"ghcr\.io/hermes-labs-ai/lintlang-woodpecker:[0-9]+\.[0-9]+\.[0-9]+@sha256:[0-9a-f]{64}\b")
    catalog = (ROOT / "integrations/woodpecker/docs.md").read_text(encoding="utf-8")
    published, = image.findall(catalog)
    # The publishing workflow tests this exact example by substituting the
    # newly built image. The catalog can lag a newer core or image build.
    for path in (".github/workflows/woodpecker.yml", "llms.txt", "llms-full.txt"):
        text = (ROOT / path).read_text(encoding="utf-8")
        assert image.findall(text) == [published], path
