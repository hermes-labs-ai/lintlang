"""Keep release integration defaults aligned with published artifacts."""

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
ACTION_SHA = "cdc8a88c1fb212a5384728ab0a2f5e4ca74107c9"
# The initializer, its guide and the hosted consumers use the first release
# with every cross-file input.
INIT_PIN = "uses: hermes-labs-ai/lintlang@ae37a92399350e66dcc2110d6d97373264a1a151 # v1.0.0"
FEATURE_PACKAGE_VERSION = "0.9.0"
FEATURE = ROOT / "integrations/devcontainer"
WOODPECKER_BUILD = "1.0.1"
WOODPECKER_CATALOG = "0.10.0"
WOODPECKER_DIGEST = "3123878470ed73c42d2aed41421a4986edce10c0fd82391e149ea680c9d47153"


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


def test_released_action_pins_match_the_maintained_release():
    expected = f"uses: hermes-labs-ai/lintlang@{ACTION_SHA} # v0.10.0"
    for path, count in {
        "src/lintlang/github_init.py": 2,
        ".github/workflows/ci.yml": 4,
        "docs/github.md": 4,
        ".github/workflows/lintlang.yml": 1,
        ".github/workflows/lintlang-advisory.yml": 1,
        ".github/workflows/skill-advisory.yml": 1,
        ".github/workflows/instruction-advisory.yml": 1,
        ".github/workflows/shared/lintlang.md": 1,
        "examples/github-code-scanning.yml": 1,
        "examples/github-reviewdog.yml": 1,
        "docs/baselines.md": 1,
    }.items():
        lines = (ROOT / path).read_text(encoding="utf-8").splitlines()
        pins = [
            line.strip().removeprefix("- ")
            for line in lines
            if "uses: hermes-labs-ai/lintlang@" in line
        ]
        current = path in {
            "src/lintlang/github_init.py", ".github/workflows/ci.yml", "docs/github.md",
            ".github/workflows/skill-advisory.yml", ".github/workflows/instruction-advisory.yml",
        }
        assert pins == [INIT_PIN if current else expected] * count, path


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


def test_woodpecker_build_uses_the_verified_wheel_and_manual_publication():
    plugin = ROOT / "integrations/woodpecker"
    requirements = (plugin / "requirements.txt").read_text(encoding="utf-8")
    assert shlex.split(requirements.replace("\\\n", "")) == [
        f"lintlang=={WOODPECKER_BUILD}",
        "--hash=sha256:35a44cd0969e55acc4c6e696bdc69e27eadadfea9fe9aeb26098be0b96ea31f9",
        "PyYAML==6.0.3",
        "--hash=sha256:9149cad251584d5fb4981be1ecde53a1ca46c891a79788c0df828d2f166bda28",
        "--hash=sha256:ba1cc08a7ccde2d2ec775841541641e4548226580ab850948cbfda66a1befcdc",
    ]
    workflow = yaml.safe_load((ROOT / ".github/workflows/woodpecker.yml").read_text(encoding="utf-8"))
    publish = workflow["jobs"]["publish"]
    smoke = workflow["jobs"]["smoke"]
    assert workflow[True]["workflow_dispatch"]["inputs"]["publish"]["default"] is False
    assert workflow["permissions"] == {"contents": "read"}
    assert publish["needs"] == "smoke"
    assert publish["if"] == (
        "github.event_name == 'workflow_dispatch' && inputs.publish && github.ref == 'refs/heads/main' "
        "&& github.repository == 'hermes-labs-ai/lintlang'"
    )
    assert publish["steps"][-1]["env"]["VERSION"] == WOODPECKER_BUILD
    assert publish["concurrency"]["group"] == f"woodpecker-image-{WOODPECKER_BUILD}"
    assert {item["arch"] for item in smoke["strategy"]["matrix"]["include"]} == {"amd64", "arm64"}
    assert f"'lintlang {WOODPECKER_BUILD}'" in smoke["steps"][1]["run"]


def test_woodpecker_instructions_match_the_verified_catalog_image():
    import re

    image = re.compile(r"ghcr\.io/hermes-labs-ai/lintlang-woodpecker:[0-9]+\.[0-9]+\.[0-9]+@sha256:[0-9a-f]{64}\b")
    catalog = (ROOT / "integrations/woodpecker/docs.md").read_text(encoding="utf-8")
    published, = image.findall(catalog)
    assert published == f"ghcr.io/hermes-labs-ai/lintlang-woodpecker:{WOODPECKER_CATALOG}@sha256:{WOODPECKER_DIGEST}"
    # The publishing workflow tests this exact example by substituting the
    # newly built image. The catalog can lag a newer core or image build.
    for path in (".github/workflows/woodpecker.yml", "llms.txt", "llms-full.txt"):
        text = (ROOT / path).read_text(encoding="utf-8")
        assert image.findall(text) == [published], path


def test_woodpecker_readme_first_run_matches_the_image_and_scanner():
    plugin = ROOT / "integrations/woodpecker"
    readme = (plugin / "README.md").read_text(encoding="utf-8")
    # Until the new image is published, both preview commands reproduce the catalog.
    runner = ["uvx", "--isolated", "--with", "PyYAML==6.0.3", f"lintlang@{WOODPECKER_CATALOG}"]
    entrypoint = (plugin / "Dockerfile").read_text(encoding="utf-8").split("ENTRYPOINT ", 1)[1]
    directory_scan = readme.split("```bash\n", 1)[1].split("```", 1)[0]
    command = shlex.split(directory_scan)
    assert command[:len(runner)] == runner
    assert ["lintlang", *command[len(runner):]] == json.loads(entrypoint)
    # The setup guide owns the image pin, so this page cannot fall behind it.
    assert "https://lintlang.ai/integrations/woodpecker" in readme
    assert "ghcr.io/" not in readme

    block = readme.split("```bash\nprintf ", 1)[1].split("```", 1)[0]
    producer, scanner = block.split("|")
    broken = "\n".join(shlex.split(producer)[1:]) + "\n"
    replacement = "description: Summarize release notes when a new version is tagged."
    assert f"`'{replacement}'`" in readme
    fixed = broken.replace("description:", replacement)
    assert fixed != broken

    command = shlex.split(scanner.replace("\\\n", ""))
    assert command[:len(runner)] == runner
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONUTF8="1")
    skill = Path("release-notes") / "SKILL.md"
    for source, code, expected in (
        (broken, 1, ("FAIL — 1 HIGH\n", f"H1.1 {skill}:3 ")),
        (fixed, 0, ("PASS — 0 findings",)),
    ):
        result = subprocess.run(
            [sys.executable, "-m", "lintlang", *command[len(runner):]],
            input=source, capture_output=True, encoding="utf-8", env=env, timeout=60,
        )
        assert result.returncode == code, result.stdout + result.stderr
        assert all(text in result.stdout for text in expected), result.stdout
