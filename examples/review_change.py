"""Compare two local instruction trees using the same installed LintLang."""

import argparse
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def compare(before: Path, after: Path) -> int:
    scan = [
        sys.executable, "-I", "-m", "lintlang", "scan", "--discover", ".",
        "--orchestration", "--format", "review", "--no-suggestions",
    ]
    with TemporaryDirectory() as directory:
        baseline = str(Path(directory).resolve() / "before.json")
        # Keep the comparison report on stdout and local diagnostics on stderr.
        reference = subprocess.run(
            [*scan, "--write-baseline", baseline], cwd=before, stdout=subprocess.DEVNULL,
        )
        if reference.returncode:
            print("Could not scan the reference tree. No comparison made.", file=sys.stderr)
            return 2
        result = subprocess.run(
            [*scan, "--baseline", baseline, "--fail-on", "review"], cwd=after,
        )
        return result.returncode if result.returncode in (0, 1) else 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    if not args.before.is_dir() or not args.after.is_dir():
        parser.error("Expected two directories.")
    before, after = args.before.resolve(), args.after.resolve()
    if (before.samefile(after) or any(before.samefile(p) for p in after.parents)
            or any(after.samefile(p) for p in before.parents)):
        parser.error("Choose non-overlapping directories for the reference and proposed change.")
    # Baseline paths are relative to the nearest Git root. Sibling exports
    # inside one checkout would give identical files different prefixes.
    for root in (before, after):
        if not (root / ".git").exists() and any((p / ".git").exists() for p in root.parents):
            parser.error("Use Git roots or export the trees outside any Git worktree.")
    return compare(before, after)


if __name__ == "__main__":
    sys.exit(main())
