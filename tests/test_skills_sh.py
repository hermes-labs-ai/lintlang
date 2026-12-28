"""The public catalog lists usable skills while the scanner keeps its H1.8 example."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from lintlang.scanner import scan_file

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "skills.sh.json").read_text(encoding="utf-8"))


def _skill_name(path: Path) -> str:
    _, frontmatter, _ = path.read_text(encoding="utf-8").split("---\n", 2)
    return yaml.safe_load(frontmatter)["name"]


def test_hide_the_incomplete_example_without_fixing_its_trigger() -> None:
    fixture = ROOT / "samples/fixtures/frontmatter-boundary/missing-trigger/SKILL.md"
    assert CONFIG["hidden"] == [_skill_name(fixture)] == ["missing-trigger"]
    assert "missing-trigger" not in CONFIG.get("redirects", {})
    assert "H1.8" in {finding.code for finding in scan_file(fixture).structural_findings}


def test_public_skills_have_separate_groups_and_install_commands() -> None:
    paths = [
        ROOT / "skills/lintlang/SKILL.md",
        ROOT / "integrations/claude-code/skills/lintlang-audit/SKILL.md",
    ]
    names = [_skill_name(path) for path in paths]
    assert names == ["lintlang", "lintlang-audit"]
    assert sorted(group["skills"] for group in CONFIG["groupings"]) == [[name] for name in names]
    guide = (ROOT / "docs/integrations.md").read_text(encoding="utf-8")
    installs = [line for line in guide.splitlines() if "add hermes-labs-ai/lintlang --skill " in line]
    assert all(line.startswith("DISABLE_TELEMETRY=1 npx skills@") for line in installs)
    assert sorted(line.split("--skill ")[1].split()[0] for line in installs) == names
