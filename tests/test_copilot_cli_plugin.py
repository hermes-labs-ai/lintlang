"""Contracts for the GitHub Copilot CLI marketplace and skill plugin."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

from lintlang import __version__

ROOT = Path(__file__).parents[1]
PLUGIN = ROOT / "integrations/copilot-cli"
SKILL = PLUGIN / "skills/lintlang-audit/SKILL.md"


def test_native_marketplace_resolves_the_copilot_plugin() -> None:
    path = ROOT / ".github/plugin/marketplace.json"
    marketplace = json.loads(path.read_text(encoding="utf-8"))
    assert marketplace["name"] == "lintlang"
    assert marketplace["owner"]["name"] == "Hermes Labs"
    (entry,) = marketplace["plugins"]
    assert entry["name"] == "lintlang"
    assert (ROOT / entry["source"]).resolve() == PLUGIN.resolve()

    readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
    assert "copilot plugin marketplace add hermes-labs-ai/lintlang" in readme
    assert "copilot plugin marketplace update lintlang" in readme
    assert "copilot plugin install lintlang@lintlang" in readme


def test_copilot_plugin_has_portable_root_manifest_and_skill() -> None:
    manifest = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["$schema"] == "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
    assert manifest["name"] == "lintlang"
    assert manifest["author"]["name"] == "Hermes Labs"
    assert manifest["license"] == "Apache-2.0"
    assert set(manifest) <= {
        "$schema", "name", "version", "description", "author", "homepage",
        "repository", "license", "keywords", "extensions",
    }
    assert SKILL.is_file()
    text = SKILL.read_text(encoding="utf-8")
    assert text.startswith("---\n")
    _, raw_metadata, body = text.split("---\n", 2)
    metadata = yaml.safe_load(raw_metadata)
    assert metadata["name"] == SKILL.parent.name == "lintlang-audit"
    assert "Python 3.10+" in metadata["compatibility"]
    assert 'lintlang scan --format json -- "$file"' in body
    assert "pass it as one argv element" in body
    assert f"uvx --from lintlang=={__version__}" in body
    assert f'uvx --from lintlang=={__version__} lintlang scan --format json -- "$file"' in body
    assert "if `lintlang --version` succeeded with another version" in body
    assert "`verdict` is `SKIPPED`" in body
    assert "If every named file is `SKIPPED`, the command exits `1`" in body


def test_copilot_install_path_and_scanner_prerequisite_are_documented() -> None:
    assert "../integrations/copilot-cli/README.md" in (ROOT / "docs/integrations.md").read_text(encoding="utf-8")
    root_skill = (ROOT / ".agents/skills/lintlang/SKILL.md").read_text(encoding="utf-8")
    assert "license: Apache-2.0" in root_skill
    assert "Requires Python 3.10+" in root_skill
    assert root_skill == (ROOT / "skills/lintlang/SKILL.md").read_text(encoding="utf-8")


def test_packaged_skill_scan_command_reports_a_real_finding(tmp_path: Path) -> None:
    target = tmp_path / "tool.yaml"
    target.write_text('tools:\n  - name: process_ticket\n    description: ""\n', encoding="utf-8")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    result = subprocess.run(
        [sys.executable, "-m", "lintlang", "scan", "--format", "json", "--", str(target)],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    reports = json.loads(result.stdout)
    assert len(reports) == 1
    report = reports[0]
    assert report["verdict"] == "FAIL"
    assert any(finding["code"] == "H1.1" for finding in report["structural_findings"])
