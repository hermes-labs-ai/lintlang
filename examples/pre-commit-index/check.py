"""Exercise the pinned pre-commit example in a disposable consumer repository."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory


def check_example(root: Path) -> None:
    # A run from a Git hook must never redirect the fixture's writes into its caller.
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_CEILING_DIRECTORIES=str(root.parent))

    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid", *args],
            cwd=root, env=env, check=True,
        )

    config = Path(__file__).with_name(".pre-commit-config.yaml")
    git("init", "--quiet", "--template=")
    shutil.copyfile(config, root / config.name)
    original = "Always ask before sending email.\n"
    (root / "AGENTS.md").write_text(original, encoding="utf-8")
    edited = root / "CLAUDE.md"
    edited.write_text(original, encoding="utf-8")
    git("add", config.name, "AGENTS.md", edited.name)
    git("commit", "--quiet", "-m", "Two matching instructions")

    def run_hook(*args: str, conflict: bool = False) -> None:
        result = subprocess.run(
            ["pre-commit", "run", "lintlang-index", "--verbose", *args], cwd=root, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        print(result.stdout.decode("utf-8", errors="replace"), end="", flush=True)
        if conflict:
            if result.returncode != 1 or b"O1: Cross-file Instruction Conflict" not in result.stdout:
                raise SystemExit("Expected the staged conflict to block with O1.")
        elif result.returncode or not all(name in result.stdout for name in (b"AGENTS.md", b"CLAUDE.md")):
            raise SystemExit("Expected a successful scan of both indexed files.")

    # Exercise normal selection even when no instruction file changed.
    run_hook()
    edited.write_text("Never ask before sending email.\n", encoding="utf-8")
    git("add", edited.name)
    edited.write_text(original, encoding="utf-8")
    # --all-files leaves the unstaged repair visible. Only the index still
    # contains the conflict with the unchanged AGENTS.md.
    run_hook("--all-files", conflict=True)
    git("add", edited.name)
    run_hook()
    print("The staged conflict blocked the check. Staging the repair cleared it.")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="lintlang-index-consumer-") as directory:
        check_example(Path(directory).resolve())
