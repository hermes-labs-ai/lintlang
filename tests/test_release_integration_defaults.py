"""Keep release integration defaults aligned with published artifacts."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACTION_SHA = "8c624b1cc71d99b57efc92148ac8d3e05209e45c"
PACKAGE_VERSION = "0.9.0"
FEATURE = ROOT / "integrations/devcontainer"


def test_release_integration_defaults_do_not_regress():
    feature = json.loads((FEATURE / "src/lintlang/devcontainer-feature.json").read_text())
    installer = (FEATURE / "src/lintlang/install.sh").read_text()
    feature_readme = (FEATURE / "src/lintlang/README.md").read_text()
    feature_test = (FEATURE / "test/lintlang/test.sh").read_text()
    initializer = (ROOT / "src/lintlang/github_init.py").read_text()
    example = (ROOT / "examples/github-code-scanning.yml").read_text()

    assert feature["version"] == "1.1.0"
    assert feature["options"]["version"]["default"] == PACKAGE_VERSION
    assert f"VERSION:-{PACKAGE_VERSION}" in installer
    assert f"The default package pin is LintLang `{PACKAGE_VERSION}`." in feature_readme
    assert f"LINTLANG_EXPECTED_VERSION:-{PACKAGE_VERSION}" in feature_test
    for workflow in (initializer, example):
        assert f"hermes-labs-ai/lintlang@{ACTION_SHA} # v0.9.0" in workflow
        assert "hermes-labs-ai/lintlang@175a9a19414aff9a1752d3b9850d6cf58d59fb32" not in workflow
        assert "hermes-labs-ai/lintlang@58e66871531eb585869336189d07b4334e963a5f" not in workflow


def test_codespaces_configuration_uses_the_published_feature_example():
    codespaces = json.loads((ROOT / ".devcontainer/lintlang/devcontainer.json").read_text())
    example = json.loads(
        (FEATURE / "examples/published-feature/.devcontainer/devcontainer.json").read_text()
    )

    for key in ("features", "image", "remoteUser"):
        assert codespaces[key] == example[key]
