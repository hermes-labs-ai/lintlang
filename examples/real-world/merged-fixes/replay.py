"""Replay two maintainer-merged instruction fixes with released LintLang 0.9.0."""

import argparse
import json
import os
import signal
import subprocess
import sys
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

VERSION = "0.9.0"
LINTLANG = (sys.executable, "-I", "-m", "lintlang")


@dataclass(frozen=True)
class Snapshot:
    commit: str
    path: str


@dataclass(frozen=True)
class Replay:
    repository: str
    pull_request: int
    before: Snapshot
    after: Snapshot
    code: str
    location: str


REPLAYS = (
    Replay(
        "bytebase/dbhub",
        447,
        Snapshot("8c09c868894f1ea011565ec35215ac36e5638c1f", "CLAUDE.md"),
        Snapshot("c02dfc809c8fcedfd058227c114219f2a4f38937", "CLAUDE.md"),
        "H4.5",
        "reference:src/interfaces/connector.ts",
    ),
    Replay(
        "bytedance/deer-flow",
        5656,
        Snapshot("36b124c7fc61d618ff099fc230920291dc1b0abb", "skills/public/vercel-deploy-claimable/SKILL.md"),
        Snapshot("61ae228b0e9485840c38ec48274d36c77f6b7d6e", "skills/public/vercel-deploy/SKILL.md"),
        "H1.9",
        "frontmatter.name",
    ),
)


def run(command, directory, env, allowed_exits=(0,)):
    use_process_group = os.name == "posix"
    with subprocess.Popen(
        command, cwd=directory, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
        start_new_session=use_process_group,
    ) as process:
        try:
            stdout, stderr = process.communicate(timeout=60)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            # Also stop Git's HTTPS and partial-clone helpers before cleaning up.
            with suppress(ProcessLookupError):
                if use_process_group:
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
            raise
    if process.returncode not in allowed_exits:
        raise RuntimeError(f"{' '.join(command)} exited {process.returncode}: {stderr.strip()}")
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def git(directory, env, *args):
    return run(("git", "-c", f"core.hooksPath={os.devnull}", *args), directory, env)


def scan(directory, env, snapshot, expected_findings):
    git(directory, env, "checkout", "--quiet", "--detach", "--no-recurse-submodules", snapshot.commit)
    commit = git(directory, env, "rev-parse", "HEAD").stdout.strip()
    path = directory / snapshot.path
    if commit != snapshot.commit or path.is_symlink() or not path.is_file():
        raise RuntimeError(f"Checkout did not produce {snapshot.path} at {snapshot.commit}")

    # LintLang only needs local Git metadata after the requested blob is present.
    offline = {**env, "GIT_ALLOW_PROTOCOL": ""}
    done = run(
        (*LINTLANG, "scan", "--fail-on", "review", "--format", "json", snapshot.path), directory, offline, (0, 1),
    )
    (report,) = json.loads(done.stdout)
    if report["file"] != snapshot.path or report["input_error"] or report["skipped"]:
        raise RuntimeError(f"Scan could not inspect {snapshot.path} at {commit}: {done.stdout.strip()}")
    findings = [{key: item[key] for key in ("code", "severity", "location")} for item in report["structural_findings"]]
    expected_verdict, expected_exit = ("REVIEW", 1) if expected_findings else ("PASS", 0)
    result = {
        "commit": commit, "file": snapshot.path, "verdict": report["verdict"],
        "exit": done.returncode, "findings": findings,
    }
    if (result["verdict"], result["exit"], findings) != (expected_verdict, expected_exit, expected_findings):
        raise RuntimeError(f"Unexpected result: {json.dumps(result)}")
    return result


def replay(scratch, env, case):
    directory = scratch / Path(case.repository).name
    directory.mkdir()
    url = f"https://github.com/{case.repository}"
    git(directory, env, "init", "--quiet", "--template=")
    git(directory, env, "remote", "add", "origin", f"{url}.git")
    git(
        directory, env, "fetch", "--quiet", "--no-tags", "--depth=1", "--filter=blob:none", "origin",
        case.before.commit, case.after.commit,
    )
    paths = sorted({f"/{case.before.path}", f"/{case.after.path}"})
    git(directory, env, "sparse-checkout", "set", "--no-cone", *paths)
    before_findings = [{"code": case.code, "severity": "medium", "location": case.location}]
    return {
        "pull_request": f"{url}/pull/{case.pull_request}",
        "before": scan(directory, env, case.before, before_findings),
        "after": scan(directory, env, case.after, []),
    }


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    # A Git hook can supply its own checkout and index through the environment.
    env = {name: value for name, value in os.environ.items() if not name.upper().startswith("GIT_")}
    env.pop("SSH_ASKPASS", None)
    env.update(
        GIT_ALLOW_PROTOCOL="https",
        GIT_ATTR_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_SYSTEM=os.devnull,
        GIT_TERMINAL_PROMPT="0",
    )
    try:
        with TemporaryDirectory(prefix="lintlang-merged-fixes-") as temp:
            scratch = Path(temp)
            version = run((*LINTLANG, "--version"), scratch, env).stdout.strip()
            if version != f"lintlang {VERSION}":
                raise RuntimeError(f"Expected lintlang {VERSION}, got {version!r}")
            results = [replay(scratch, env, case) for case in REPLAYS]
    except (KeyError, OSError, RuntimeError, subprocess.TimeoutExpired, TypeError, ValueError) as error:
        print(f"Replay could not be verified: {error}", file=sys.stderr)
        return 1

    print(json.dumps({"lintlang": VERSION, "replays": results}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
