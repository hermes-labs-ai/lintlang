"""Exercise the two built distributions in disposable Windows 11 runner directories."""

import ctypes
import hashlib
import json
import os
import subprocess
import sys
import sysconfig
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

import tomllib

TARGET = Path("long folder") / "agent.py"
PROBE = b"CONFIDENCE_THRESHOLD = 0.75\n"


def run(root, command, status=0):
    result = subprocess.run(command, cwd=root, capture_output=True, timeout=120)
    if result.returncode != status:
        raise RuntimeError(f"{command} exited {result.returncode}, expected {status}: {result.stderr!r}")
    return result.stdout


def check_shell(root, shell, version):
    # Use native PowerShell redirection. PS 5.1 can write UTF-16LE with a BOM.
    for name in ("console.json", "module.json", "demo.json"):
        (root / name).unlink(missing_ok=True)
    script = r"""
$ErrorActionPreference = 'Stop'
$PSVersionTable.PSVersion.ToString()
& .\.venv\Scripts\lintlang.exe scan AGENTS.md --format json > console.json
if ($LASTEXITCODE -ne 0) { exit 1 }
& .\.venv\Scripts\python.exe -m lintlang scan AGENTS.md --format json > module.json
if ($LASTEXITCODE -ne 0) { exit 1 }
'min_score = 9007199254740992' | Set-Content -Encoding ascii score.py
& .\.venv\Scripts\lintlang.exe scan score.py --write-baseline demo.json | Out-Null
if ($LASTEXITCODE -ne 0) { exit 2 }
& .\.venv\Scripts\lintlang.exe scan score.py --baseline demo.json --fail-on review | Out-Null
if ($LASTEXITCODE -ne 0) { exit 3 }
'min_score = 9007199254740993' | Set-Content -Encoding ascii score.py
$report = & .\.venv\Scripts\lintlang.exe scan score.py --baseline demo.json --fail-on review --show-all
if ($LASTEXITCODE -ne 1 -or !($report -match 'P1') -or !($report -match '9007199254740993')) { exit 4 }
exit 0
"""
    actual = run(root, [shell, "-NoProfile", "-NonInteractive", "-Command", script]).decode("ascii").strip()
    assert actual.startswith(version), actual
    console, module = ((root / f"{name}.json").read_bytes() for name in ("console", "module"))
    assert json.loads(console) == json.loads(module)
    (row,) = json.loads(console)
    assert row["file"] == "AGENTS.md" and row["verdict"] == "PASS" and not row["structural_findings"]
    print("PowerShell", actual, "console and module PASS", "UTF-16LE" if console.startswith(b"\xff\xfe") else "UTF-8")
    print("PowerShell", actual, "P1 baseline and one-unit edit PASS")


def quickstart(root, commands, version):
    (root / "AGENTS.md").write_bytes(b"# Instructions\nWrite a short greeting.\n")
    for cmd in commands:
        assert run(root, [*cmd, "--version"]).strip() == f"lintlang {version}".encode()
        assert b"PASS" in run(root, [*cmd, "scan", "AGENTS.md"])
    check_shell(root, "powershell.exe", "5.1.")
    check_shell(root, "pwsh.exe", "7.")
    run(root, ["cmd.exe", "/d", "/c", r".venv\Scripts\lintlang.exe scan AGENTS.md --format json > report.json"])
    report = (root / "report.json").read_text(encoding="utf-8")
    assert json.loads(report) == json.loads((root / "console.json").read_bytes())
    (root / "AGENTS.md").write_bytes(b"# Instructions\nAlways run tests\nbefore shipping.\n")
    for verb, expected in [("Never", "O1"), ("Always", None), ("Always", "O4")]:
        (root / "CLAUDE.md").write_bytes(f"# Instructions\n{verb} run tests before shipping.\n".encode())
        args = ["scan", "AGENTS.md", "CLAUDE.md", "--orchestration", "--fail-on", "review", "--format", "json"]
        if expected == "O4":
            args.extend(["--require-directive", "Keep logs private."])
        a, b = (json.loads(run(root, [*cmd, *args], int(bool(expected)))) for cmd in commands)
        assert a == b and [r["verdict"] for r in a] == ["REVIEW" if expected else "PASS", "PASS"]
        assert [f["code"] for r in a for f in r["structural_findings"]] == ([expected] if expected else [])
        print(expected or "repair", "console and module agree")


def check_reports(root, cmd, source, outside=False):
    def scan(fmt):
        status = int(outside and fmt != "json")
        return json.loads(run(root, [*cmd, "scan", source, "--format", fmt], status))

    (row,) = scan("json")
    assert row["verdict"] == "REVIEW" and [f["code"] for f in row["structural_findings"]] == ["P1"]
    (sarif,) = scan("sarif")["runs"]
    gitlab = scan("gitlab")
    assert sarif["invocations"][0]["executionSuccessful"] is (not outside)
    if outside:
        assert sarif["results"] == [] and gitlab == []
        return
    (finding,) = sarif["results"]
    (location,) = finding["locations"]
    loc = location["physicalLocation"]
    assert finding["ruleId"] == "P1" and loc["region"]["startLine"] == 1
    assert loc["artifactLocation"]["uri"] == quote(TARGET.as_posix())
    (issue,) = gitlab
    assert issue["check_name"] == "P1"
    assert issue["location"] == {"path": TARGET.as_posix(), "lines": {"begin": 1}}


@contextmanager
def drive(root, letter, connect, disconnect):
    # Reserve only a free letter in the ephemeral runner and undo our own mapping.
    path = Path(letter + "\\")
    if ctypes.windll.kernel32.GetDriveTypeW(str(path)) != 1:  # DRIVE_NO_ROOT_DIR
        raise RuntimeError(f"{letter} is already in use")
    run(root, connect)
    try:
        # An SMB mapping can report different device IDs for the same file.
        assert (path / TARGET).read_bytes() == PROBE
        yield path
    finally:
        run(root, disconnect)


def check_paths(root, cmd):
    (root / ".git").mkdir()
    (root / TARGET).parent.mkdir()
    (root / TARGET).write_bytes(PROBE)
    check_reports(root, cmd, TARGET)
    (root.parent / "outside").mkdir()
    for name, outside in [("inside", False), ("outside", True)]:
        target = root.parent / "outside" if outside else (root / TARGET).parent
        if outside:
            (target / TARGET.name).write_bytes(PROBE)
        alias = root / f"{name}.py"
        alias.symlink_to(target / TARGET.name)
        run(root, ["cmd.exe", "/d", "/c", "mklink", "/J", name, target])
        for link in [alias, root / name / TARGET.name]:
            assert link.samefile(target / TARGET.name)
            check_reports(root, cmd, link, outside)
        print(name, "symlink and junction checked")

    # Replay the absolute and relative drive cases from #488 against a local fixture.
    buf = ctypes.create_unicode_buffer(32768)
    n = ctypes.windll.kernel32.GetShortPathNameW(str(root), buf, len(buf))
    assert 0 < n < len(buf)
    short = Path(buf.value)
    assert short != root and short.samefile(root)
    check_reports(root, cmd, short / TARGET)
    check_reports(short, cmd, TARGET)
    print("8.3 input and working directory checked")

    with drive(root, "X:", ["subst", "X:", root], ["subst", "X:", "/D"]) as path:
        check_reports(path, cmd, TARGET)
        check_reports(path, cmd, path / TARGET)
    print("SUBST relative and absolute checked")

    # Reuse the runner's existing localhost share. Never create a share or persist a mapping.
    unc = rf"\\localhost\{root.drive[0]}$" + str(root)[2:]
    with drive(root, "Y:", ["net", "use", "Y:", unc, "/persistent:no"], ["net", "use", "Y:", "/D", "/Y"]) as path:
        assert ctypes.windll.kernel32.GetDriveTypeW(str(path)) == 4  # DRIVE_REMOTE
        check_reports(path, cmd, TARGET)
        check_reports(path, cmd, path / TARGET)
    print("mapped drive relative and absolute checked")


def main():
    if not __debug__ or sys.platform != "win32" or os.getenv("HOSTED_ENVIRONMENT") != "github-hosted":
        raise RuntimeError("Run only in the hosted Windows job with assertions enabled")
    windows = sys.getwindowsversion()
    assert windows.build >= 22000 and windows.product_type == 1
    print("Windows build", windows.build, sys.version, sysconfig.get_platform())
    version = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    for suffix in ("-py3-none-any.whl", ".tar.gz"):
        package = Path("dist", f"lintlang-{version}{suffix}").resolve(strict=True)
        print(package.name, hashlib.sha256(package.read_bytes()).hexdigest(), flush=True)
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch).resolve() / "café demo"
            root.mkdir()
            run(root, [sys.executable, "-I", "-m", "venv", ".venv"])
            scripts = root / ".venv" / "Scripts"
            python = scripts / "python.exe"
            run(root, [python, "-I", "-m", "pip", "install", "--no-cache-dir", package, "PyYAML==6.0.5"])
            run(root, [python, "-I", "-m", "pip", "check"])
            commands = [[scripts / "lintlang.exe"], [python, "-m", "lintlang"]]
            quickstart(root, commands, version)
            check_paths(root, commands[0])


if __name__ == "__main__":
    main()
