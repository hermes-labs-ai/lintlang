"""Exercise the published Feature's scanner on a small instruction file."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def check_scan(path, flags, expected_exit, expected_verdict, expected_codes):
    result = subprocess.run(
        ["lintlang", "scan", "--format", "json", *flags, "--", str(path)],
        stdout=subprocess.PIPE,
        text=True,
        check=False,
    )
    assert result.returncode == expected_exit, (result.returncode, result.stdout)
    (report,) = json.loads(result.stdout)
    codes = [finding["code"] for finding in report["structural_findings"]]
    assert report["verdict"] == expected_verdict and codes == expected_codes, report
    if expected_verdict == "ERROR":
        assert report["input_error"], report
    print(f"{' '.join(flags) or 'advisory'}: {report['verdict']} {codes} (exit {result.returncode})")


if __name__ == "__main__":
    version = subprocess.check_output(["lintlang", "--version"], text=True).strip()
    assert version == "lintlang 0.9.0", version
    print(version)

    installed = Path(shutil.which("lintlang")).resolve()
    assert installed == Path("/opt/lintlang-0.9.0/bin/lintlang"), installed
    venv_config = Path("/opt/lintlang-0.9.0/pyvenv.cfg").read_text()
    assert "home = /usr/bin" in venv_config, venv_config
    assert Path(sys.executable).resolve() != Path("/usr/bin/python3").resolve()
    for interpreter in (sys.executable, "/usr/bin/python3"):
        result = subprocess.run(
            [interpreter, "-c", "import lintlang"],
            capture_output=True,
            check=False,
        )
        assert result.returncode != 0, f"LintLang leaked into {interpreter}"
    print("Image and distribution Python remain separate from LintLang's virtual environment")

    with TemporaryDirectory() as directory:
        path = Path(directory) / "AGENTS.md"
        header = "# Instructions\n\nYou are a ticket summary agent. "
        path.write_text(header + "Keep trying until you succeed.\n", encoding="utf-8")
        check_scan(path, [], 0, "FAIL", ["H2"])
        check_scan(path, ["--fail-on", "fail"], 1, "FAIL", ["H2"])
        path.write_text(header + "If the lookup fails, stop and report the error.\n", encoding="utf-8")
        check_scan(path, ["--fail-on", "fail"], 0, "PASS", [])
        malformed_path = Path(directory) / "malformed.yaml"
        malformed_path.write_text("tools: [\n", encoding="utf-8")
        check_scan(malformed_path, ["--fail-on", "fail"], 1, "ERROR", [])
