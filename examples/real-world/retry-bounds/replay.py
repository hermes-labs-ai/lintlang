"""Replay the retry comparison on local text. No skills are installed or run."""

from __future__ import annotations

import argparse
import hashlib
import json
import tarfile
from pathlib import Path

from lintlang.scanner import scan_source

HERE = Path(__file__).resolve().parent
EXPECTED = {"hazard-unbounded-retry": [12], "hazard-unbounded-loop": [12]}


def h2(text: str, path: str) -> list[int]:
    result = scan_source(text, path, explicit=True)
    if result.input_error:
        raise ValueError(f"Could not inspect {path}")
    return [
        finding.source_region.start_line if finding.source_region else 0
        for finding in result.structural_findings
        if finding.pattern_id == "H2"
    ]


def retry_matcher():
    # Private APIs at the pinned revision. Only the lexical matcher is compared.
    from skillevaluator.quality_config import load_quality_config
    from skillevaluator.validators.quality_score import _terms_regex
    from skillevaluator.validators.unbounded_retry import (
        UnboundedRetryPatterns,
        find_unbounded_retries,
        unbounded_retry_lines,
    )

    rule = load_quality_config()["error_handling"]["unbounded_retry"]
    if rule["points"] != 0:
        raise ValueError("Expected the opt-in rule to be off by default")
    patterns = UnboundedRetryPatterns(*(_terms_regex(rule[k]) for k in ("actions", "terms", "bounds", "negations")))
    return lambda text: unbounded_retry_lines(find_unbounded_retries(text, patterns))


def skill_files(archive: Path, revision: str, count: int, expected_digest: str) -> dict[str, str]:
    # Never check out scripts, resolve links, or write archive paths to disk.
    files = {}
    with tarfile.open(archive, "r|gz") as source:
        for member in source:
            root, _, path = member.name.partition("/")
            if not member.isfile() or not path.endswith("/SKILL.md") or "skills" not in path.split("/")[:-1]:
                continue
            if not root.endswith("-" + revision) or path in files or len(files) >= count or member.size > 2**21:
                raise ValueError(f"Unexpected skill entry in {archive}")
            files[path] = source.extractfile(member).read()
    digest = hashlib.sha256()
    for path, data in sorted(files.items()):
        digest.update(f"{path}\0{hashlib.sha256(data).hexdigest()}\n".encode())
    if len(files) != count or digest.hexdigest() != expected_digest:
        raise ValueError(f"Skill files do not match the pinned snapshot in {archive}")
    return {path: data.decode("utf-8") for path, data in files.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives", type=Path, help="also compare the five local archives with SkillEvaluator")
    args = parser.parse_args()
    template = (HERE / "word-count.md.in").read_text(encoding="utf-8")
    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    if len(cases) != 12 or not EXPECTED.keys() <= cases.keys():
        raise ValueError("Incomplete control set")
    matcher = retry_matcher() if args.archives else None
    for name, instruction in cases.items():
        text = template.format(name=name, instruction=instruction)
        lines = h2(text, f"{name}/SKILL.md")
        if lines != EXPECTED.get(name, []) or (matcher and matcher(text) != lines):
            raise ValueError(f"Unexpected result for {name}")
        if lines:
            print(f"H2 at {name}/SKILL.md:{lines[0]} — {instruction}")
    print(f"{len(cases)} controls checked. Bounded retry and prohibition are clear of H2.")
    if not matcher:
        return

    for row in (HERE / "sources.tsv").read_text(encoding="utf-8").splitlines():
        repo, revision, count, digest = row.split("\t")
        archive = args.archives / (repo.replace("/", "--") + ".tar.gz")
        files = skill_files(archive, revision, int(count), digest)
        print(f"{repo} {revision} — {len(files)} files")
        for path, text in sorted(files.items()):
            lint_lines, retry_lines = h2(text, path), matcher(text)
            if lint_lines or retry_lines:
                print(f"  {path}  H2={lint_lines}  SkillEvaluator={retry_lines}")


if __name__ == "__main__":
    main()
