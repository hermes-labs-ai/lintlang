"""Select the shell used by GitHub Actions workflow tests."""

import os
import shutil
from pathlib import Path


def bash() -> str:
    if os.name != "nt":
        return "bash"
    git = shutil.which("git")
    candidates = []
    if git:
        git_path = Path(git).resolve()
        candidates.extend((git_path.parent / "bash.exe", git_path.parent.parent / "bin" / "bash.exe"))
    for variable in ("ProgramFiles", "ProgramFiles(x86)"):
        if os.environ.get(variable):
            candidates.append(Path(os.environ[variable]) / "Git" / "bin" / "bash.exe")
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    raise RuntimeError("Git Bash is required for the workflow shell tests on Windows")
