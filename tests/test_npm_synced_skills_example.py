"""The npm skill example checks provenance before scanning content."""

import json
from pathlib import Path
from runpy import run_path

import pytest

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "npm-synced-skills" / "check.py"
SKILL = Path(".agents/skills/review/SKILL.md")
PACKAGE = "@acme/reviewer"


def write_json(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def installed_project(tmp_path):
    root = tmp_path.resolve()
    source = root / "node_modules" / PACKAGE / "SKILL.md"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"# Instructions\nReview the draft.\n")
    write_json(source.with_name("package.json"), {"name": PACKAGE, "version": "1.0.0"})
    write_json(root / "package.json", {"devDependencies": {PACKAGE: "1.0.0"}})
    entry = {
        "sourceType": "node_modules",
        "source": PACKAGE,
        "version": "1.0.0",
        "skillPath": "SKILL.md",
    }
    write_json(root / "skills-lock.json", {"version": 2, "skills": {"review": entry}})
    (root / SKILL).parent.parent.mkdir(parents=True)
    return root, source


def checked_skill(root):
    return run_path(str(EXAMPLE))["synced_skill"](root, "review", PACKAGE)


def test_matching_copy_then_changed_package(installed_project):
    root, source = installed_project
    copy = root / SKILL
    copy.parent.mkdir()
    copy.write_bytes(source.read_bytes())
    assert checked_skill(root) == (SKILL, source.read_bytes())

    write_json(source.with_name("package.json"), {"name": PACKAGE, "version": "1.0.1"})
    with pytest.raises(ValueError, match="version differs"):
        checked_skill(root)

    write_json(source.with_name("package.json"), {"name": PACKAGE, "version": "1.0.0"})
    source.write_bytes(b"# Instructions\nRetry until success.\n")
    with pytest.raises(ValueError, match="differs from the installed package"):
        checked_skill(root)


def test_link_must_point_to_locked_skill(installed_project):
    root, source = installed_project
    slot = (root / SKILL).parent
    try:
        slot.symlink_to(source.parent, target_is_directory=True)
    except OSError:
        pytest.skip("Symlinks are unavailable")
    assert checked_skill(root) == (SKILL, source.read_bytes())

    slot.unlink()
    other = source.parent.parent / "other"
    other.mkdir()
    (other / "SKILL.md").write_bytes(source.read_bytes())
    slot.symlink_to(other, target_is_directory=True)
    with pytest.raises(ValueError, match="points away from the locked package skill"):
        checked_skill(root)
