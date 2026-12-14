"""Check one npm dependency's synced SKILL.md using the project's skills lock."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

NAME = r"[a-z0-9][a-z0-9._-]*"
DEPENDENCY_FIELDS = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")


def regular_file(path: Path) -> Path:
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError(f"Expected an ordinary file at {path}")
    return path


def read_object(path: Path) -> dict:
    value = json.loads(regular_file(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object at {path}")
    return value


def synced_skill(root: Path, skill: str, package: str) -> tuple[Path, bytes]:
    if not re.fullmatch(NAME, skill) or not re.fullmatch(rf"(?:@{NAME}/)?{NAME}", package):
        raise ValueError("Use a literal installed skill name and npm package name")

    manifest = read_object(root / "package.json")
    direct_dependencies = [manifest.get(field, {}) for field in DEPENDENCY_FIELDS]
    if not any(isinstance(dependencies, dict) and package in dependencies for dependencies in direct_dependencies):
        raise ValueError(f"Declare {package} directly in this project's package.json")

    lock = read_object(root / "skills-lock.json")
    entries = lock.get("skills")
    if lock.get("version") != 2 or not isinstance(entries, dict):
        raise ValueError("Expected a version 2 skills-lock.json from skills sync")
    entry = entries.get(skill)
    if not isinstance(entry, dict) or entry.get("sourceType") != "node_modules" or entry.get("source") != package:
        raise ValueError(f"skills-lock.json must map {skill} to the npm dependency {package}; check the sync output")

    package_root = root / "node_modules" / package
    installed = read_object(package_root / "package.json")
    if installed.get("name") != package:
        raise ValueError(f"Expected {package} at {package_root}")
    version = installed.get("version")
    if not isinstance(version, str) or not version or entry.get("version") != version:
        raise ValueError(f"The installed {package} version differs from skills-lock.json; rerun skills sync")

    skill_path = entry.get("skillPath")
    parts = skill_path.split("/") if isinstance(skill_path, str) else []
    canonical_parts = all(re.fullmatch(r"[\w.-]+", part) and not part.endswith(".") for part in parts)
    if not parts or parts[-1] != "SKILL.md" or not canonical_parts:
        raise ValueError("The locked skillPath must be a relative package path to SKILL.md")
    source = regular_file(package_root.joinpath(*parts))
    content = source.read_bytes()

    shared = root / ".agents" / "skills"
    if shared.resolve(strict=True) != shared:
        raise ValueError("Expected an ordinary .agents/skills directory inside the project")
    slot = shared / skill
    if slot.is_symlink():
        if slot.resolve(strict=True) != source.parent:
            raise ValueError(f"{slot.relative_to(root)} points away from the locked package skill; rerun skills sync")
    elif regular_file(slot / "SKILL.md").read_bytes() != content:
        local_path = slot.relative_to(root) / "SKILL.md"
        raise ValueError(f"{local_path} differs from the installed package; rerun skills sync --copy")
    return slot.relative_to(root) / "SKILL.md", content


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skill", help="Name under .agents/skills, for example agent-browser")
    parser.add_argument("package", help="Direct npm dependency that should provide the skill")
    parser.add_argument("--fail-on", choices=("fail", "review"), help="Apply LintLang's verdict threshold")
    args = parser.parse_args()

    try:
        path, content = synced_skill(Path.cwd().resolve(), args.skill, args.package)
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(2, f"Synced skill check: {error}\n")

    command = [sys.executable, "-I", "-m", "lintlang", "scan", "-", "--stdin-filename", path.as_posix()]
    if args.fail_on:
        command.extend(("--fail-on", args.fail_on))
    return subprocess.run(command, input=content, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
