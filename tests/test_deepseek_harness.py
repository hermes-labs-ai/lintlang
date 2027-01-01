"""Contracts for the DeepSeek Harness Git subpackage and its install instructions."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).parents[1]
BUNDLE = ROOT / "integrations/deepseek-harness"


def test_dsh_engine_range_tracks_only_the_documented_hosts() -> None:
    manifest = json.loads((BUNDLE / "package.json").read_text(encoding="utf-8"))
    hosts = ("0.2.2-rc.5", "0.3.0-rc.2", "0.3.0-rc.3", "0.3.0-rc.4", "0.4.0-rc.2")
    # DSH checks prereleases, so a broad interval would also admit untested builds.
    assert manifest["engines"]["dsh"] == " || ".join(hosts)
    guide = (BUNDLE / "README.md").read_text(encoding="utf-8")
    matrix = (ROOT / "docs/integrations.md").read_text(encoding="utf-8")
    row = next(line for line in matrix.splitlines() if line.startswith("| DeepSeek Harness |"))
    assert f"Bundle `{manifest['version']}`" in guide
    for host in hosts:
        assert host in guide and host in row


def test_dsh_install_targets_the_skill_bundle_instead_of_the_root_pi_package() -> None:
    manifest = json.loads((BUNDLE / "package.json").read_text(encoding="utf-8"))
    assert manifest["repository"]["directory"] == BUNDLE.relative_to(ROOT).as_posix()
    guide = (BUNDLE / "README.md").read_text(encoding="utf-8")
    assert f"&path:/{manifest['repository']['directory']}'" in guide
    patch = BUNDLE / manifest["dsh"]["bundle"]["patch"]
    inserts = yaml.safe_load(patch.read_text(encoding="utf-8"))[0]["insert"]
    assert inserts == [{"id": "hermes-lintlang-skill", "name": manifest["name"]}]
    assert (BUNDLE / manifest["main"]).is_file()
    assert (BUNDLE / "skills/lintlang/SKILL.md").is_file()
