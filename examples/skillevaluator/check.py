"""Run SkillEvaluator quality checks with an optional LintLang advisory."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TextIO


def lint_skill(skill: Path, enabled: bool) -> dict:
    result = {"status": "disabled", "version": None, "verdict": None, "findings": []}
    if not enabled:
        return result

    lintlang = shutil.which("lintlang")
    if lintlang is None:
        return result | {
            "status": "unavailable",
            "reason": "Install LintLang and put its lintlang command on PATH, then rerun with --lintlang.",
        }

    result["status"] = "error"
    try:
        version = lintlang_command(lintlang, "--version").strip().split()
        if len(version) != 2 or version[0] != "lintlang" or not version[1].isprintable():
            raise ValueError("unexpected version output")
        result["version"] = version[1]
        source = skill / "SKILL.md"
        if source.is_symlink() or not source.is_file():
            return result | {"reason": "Use a skill directory with a regular SKILL.md file."}
        rows = json.loads(lintlang_command(lintlang, "scan", str(source), "--format", "json"))
        if not isinstance(rows, list) or len(rows) != 1:
            raise ValueError("expected one scan result")
        row = rows[0]
        if (
            row["file"] != str(source)
            or row["input_error"] is not None
            or row["skipped"] is not None
            or row["not_inspected"] != []
            or row["inspected"]["instructions"] != 1
            or row["verdict"] not in ("PASS", "REVIEW", "FAIL")
        ):
            raise ValueError("the instruction file was not fully inspected")
        findings = row["structural_findings"]
        if not isinstance(findings, list) or (not findings and row["verdict"] != "PASS"):
            raise ValueError("the findings do not match the verdict")
        result["findings"] = [diagnostic(finding) for finding in findings]
        result["verdict"] = row["verdict"]
        result["status"] = "findings" if findings else "clean"
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        result["reason"] = "Run lintlang scan SKILL.md --format json in the skill directory to inspect the error."
    return result


def lintlang_command(executable: str, *arguments: str) -> str:
    return subprocess.run(
        [executable, *arguments],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        encoding="utf-8",
        timeout=30,
        check=True,
    ).stdout


def diagnostic(finding: dict) -> dict:
    fields = {key: finding[key] for key in ("code", "severity", "description", "suggestion")}
    if not all(isinstance(value, str) for value in fields.values()):
        raise ValueError("invalid finding text")
    line = finding["line"]
    if line is not None and (type(line) is not int or line < 1):
        raise ValueError("invalid finding line")
    return {"file": "SKILL.md", "line": line, **fields}


def show_advisory(report: dict, display: TextIO) -> None:
    version = f" {report['version']}" if report["version"] else ""
    verdict = f" ({report['verdict']})" if report["verdict"] else ""
    print(f"LintLang{version} static advisory: {report['status']}{verdict}", file=display)
    if report.get("reason"):
        print(f"  {report['reason']}", file=display)
    for finding in report["findings"]:
        location = finding["file"]
        if finding["line"] is not None:
            location += f":{finding['line']}"
        message = f"  {location} [{finding['code']} {finding['severity']}] {finding['description']}"
        print("".join(character if character.isprintable() else " " for character in message), file=display)
        if finding["suggestion"]:
            print(
                "    " + "".join(character if character.isprintable() else " " for character in finding["suggestion"]),
                file=display,
            )


def display_advisory(report: dict, terminal: TextIO | None) -> None:
    if terminal is None:
        return
    # Keep pending output off the terminal's standard buffer if a write fails.
    with (
        suppress(OSError, UnicodeError),
        open(terminal.fileno(), "w", encoding=terminal.encoding, errors="backslashreplace", closefd=False) as display,
    ):
        show_advisory(report, display)


def write_advisory(destination: Path, report: dict) -> None:
    pending = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=destination.parent, prefix=".lintlang-advisory-", delete=False
        ) as temporary:
            pending = Path(temporary.name)
            temporary.write(json.dumps(report, indent=2) + "\n")
        pending.replace(destination)
    finally:
        if pending is not None:
            with suppress(OSError):
                pending.unlink(missing_ok=True)


def inside_skill(output: Path, skill: Path) -> bool:
    skill_stat = skill.stat()
    for ancestor in (output, *output.parents):
        try:
            ancestor_stat = ancestor.stat()
        except FileNotFoundError:
            continue
        if os.path.samestat(ancestor_stat, skill_stat):
            return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skill", type=Path, help="A local skill directory containing SKILL.md")
    parser.add_argument("--output", type=Path, required=True, help="New report directory outside the skill")
    parser.add_argument("--min-score", type=int, default=80, help="SkillEvaluator minimum quality score (default: 80)")
    parser.add_argument("--lintlang", action="store_true", help="Run the installed lintlang command on SKILL.md")
    args = parser.parse_args()

    evaluator = shutil.which("skillevaluator")
    if evaluator is None:
        parser.error("Install SkillEvaluator and put its skillevaluator command on PATH.")
    skill = args.skill.resolve()
    if not skill.is_dir() or not (skill / "SKILL.md").is_file():
        parser.error("Provide a skill directory containing SKILL.md.")
    try:
        output = args.output.resolve()
        if inside_skill(output, skill):
            parser.error("Choose a new report directory outside the skill.")
    except (OSError, RuntimeError) as error:
        parser.exit(2, f"Cannot verify report directory location: {error}\n")
    try:
        output.mkdir(parents=True, exist_ok=False)
    except OSError as error:
        parser.exit(2, f"Cannot create report directory: {error}\n")

    native = subprocess.run(
        [
            evaluator,
            "quality-check",
            str(skill),
            "--min-score",
            str(args.min_score),
            "-r",
            "cli",
            "-r",
            "json",
            "-o",
            str(output / "quality"),
        ],
        check=False,
    )
    advisory = lint_skill(skill, args.lintlang)
    try:
        write_advisory(output / "lintlang-advisory.json", advisory)
    except OSError:
        unavailable = {
            "status": "unavailable",
            "version": advisory["version"],
            "verdict": None,
            "findings": [],
            "reason": "Could not write lintlang-advisory.json to the report directory.",
        }
        display_advisory(unavailable, sys.stderr)
    else:
        display_advisory(advisory, sys.stdout)
    return native.returncode if native.returncode >= 0 else 128 - native.returncode


if __name__ == "__main__":
    raise SystemExit(main())
