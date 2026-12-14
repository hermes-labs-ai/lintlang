"""Scan the reviewed SKILL.md from a native ZIP-format skill package."""

import argparse
import os
import stat
import subprocess
import sys
from pathlib import Path
from zipfile import BadZipFile, ZipFile

RUN_LINTLANG = """
import sys

try:
    from lintlang.cli import main
except ModuleNotFoundError as error:
    print(f"Install LintLang in this Python environment ({error}).", file=sys.stderr)
    raise SystemExit(2) from None

raise SystemExit(main())
"""


def archived_instructions(source: Path, package: Path) -> tuple[str, bytes]:
    entry = f"{source.parent.name}/SKILL.md"
    reviewed = source.read_bytes()
    with ZipFile(package) as archive:
        candidates = []
        for member in archive.infolist():
            path = member.filename.removesuffix("/")
            parts = path.split("/")
            if (
                member.orig_filename != member.filename
                or "\\" in path
                or ":" in path
                or any(part in ("", ".", "..") or part.endswith((" ", ".")) for part in parts)
            ):
                raise ValueError(f"Noncanonical member path in the package: {member.orig_filename!r}.")
            if parts[0] != source.parent.name or (len(parts) == 1 and not member.is_dir()):
                raise ValueError(f"Expected all package members inside {source.parent.name!r}.")
            if stat.S_ISLNK(member.external_attr >> 16):
                raise ValueError(f"Symbolic link in the package: {path!r}.")
            if len(parts) > 1 and parts[1].casefold() == "skill.md":
                candidates.append(member)
        if len(candidates) != 1 or candidates[0].filename != entry:
            raise ValueError(f"Expected exactly one {entry} in the package.")
        member = candidates[0]
        if stat.S_IFMT(member.external_attr >> 16) not in (0, stat.S_IFREG):
            raise ValueError(f"Expected a regular file at {entry} in the package.")
        try:
            content = archive.read(member) if member.file_size == len(reviewed) else None
        except Exception as error:
            raise ValueError(f"Cannot read packaged {entry}: {error}") from error
        if content != reviewed:
            raise ValueError(f"Packaged {entry} differs from the source. Rebuild the package and rerun this check.")
    return entry, content


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skill_dir", type=Path, help="Reviewed source directory containing SKILL.md")
    parser.add_argument("package", type=Path, help="ZIP-format skill archive, including .zip and .skill files")
    parser.add_argument("--fail-on", choices=("fail", "review"), help="Apply LintLang's optional verdict threshold")
    args = parser.parse_args()

    try:
        source = Path(os.path.abspath(args.skill_dir)) / "SKILL.md"
        entry, content = archived_instructions(source, args.package)
    except (BadZipFile, EOFError, OSError, RuntimeError, ValueError) as error:
        parser.exit(2, f"Skill package check: {error}\n")

    print(f"Scanning {entry} from {args.package}", flush=True)
    command = [sys.executable, "-I", "-c", RUN_LINTLANG, "scan", "-", "--stdin-filename", entry]
    if args.fail_on:
        command.extend(("--fail-on", args.fail_on))
    return subprocess.run(command, input=content, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
