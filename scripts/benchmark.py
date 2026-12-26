"""Time warm scan_source batches with deterministic, checked results. See docs/benchmarks.md."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import statistics
import sys
from dataclasses import asdict
from pathlib import Path
from time import perf_counter_ns

import yaml

ROOT = Path(__file__).resolve().parents[1]


def workloads() -> dict[str, dict[str, str]]:
    samples = (
        "clean_config.yaml", "bad_agent_config.json", "bad_system_prompt.txt", "bad_tool_descriptions.yaml",
        "dify-order-status.yml", "poisoned_tool_descriptions.yaml", "h4_carryover.yaml", "h6_single_output.yaml",
        "mixed_issues.yaml", "two-wraps.yaml", "wrapped-instructions.yaml", "python_utf8_sig.py",
    )
    sections = "".join(
        f"## Service {i}\n\n"
        "- Run the local checks before editing the service.\n"
        "- Write a short summary of the changes.\n"
        '- Treat "Retry until success" as an example.\n\n'
        for i in range(32)
    )
    defects = (
        "Retry until success.\n",
        "Remember everything.\n",
        "Be concise.\n",
        "Return JSON only. Return XML only.\n",
    )
    return {
        "samples": {name: (ROOT / "samples" / name).read_text(encoding="utf-8-sig") for name in samples},
        "instructions": {
            f"guide-{i}.md": sections + suffix for i, suffix in enumerate(("", *defects))
        },
        "prompts": {
            f"prompt-{i}.txt": f"You are a translator for project {i}. Return a plain text summary.\n" + defects[i % 4]
            for i in range(100)
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "src", help="src directory to measure")
    parser.add_argument("--repeat", type=int, default=11, help="timed batches per workload")
    args = parser.parse_args()
    source = args.source.resolve()
    if args.repeat < 1 or not (source / "lintlang" / "__init__.py").is_file():
        parser.error("supply a positive repeat count and a src directory containing lintlang")
    sys.path.insert(0, str(source))
    from lintlang import scanner
    from lintlang.report import compute_verdict

    if Path(scanner.__file__).resolve() != source / "lintlang" / "scanner.py":
        raise SystemExit("wrong scanner imported")
    print(platform.platform(), platform.machine(), platform.python_version(), "PyYAML", yaml.__version__)

    def scan(inputs: dict[str, str]):
        return [scanner.scan_source(text, path) for path, text in inputs.items()]

    for name, inputs in workloads().items():
        results = scan(inputs)  # Warm up imports and compiled patterns before timing.
        if any(result.input_error or result.skipped for result in results):
            raise SystemExit(f"{name}: incomplete scan")
        if name == "instructions":
            actual = [[f.pattern_id for f in result.structural_findings] for result in results]
            if actual != [[], ["H2"], ["H4"], ["H5"], ["H6"]]:
                raise SystemExit(f"unexpected instruction findings: {actual}")
        if name == "samples":
            if compute_verdict(results[0]) != "PASS":
                raise SystemExit("clean sample failed")
            if {f.pattern_id for r in results for f in r.structural_findings} != {f"H{i}" for i in range(1, 8)}:
                raise SystemExit("expected all seven structural rules across the samples")
        payload = [(compute_verdict(result), asdict(result)) for result in results]
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True, default=lambda item: item.value).encode()).hexdigest()
        times = []
        for _ in range(args.repeat):
            start = perf_counter_ns()
            measured = scan(inputs)
            times.append((perf_counter_ns() - start) / 1e6)
            if measured != results:
                raise SystemExit(f"{name}: nondeterministic results")
        print(f"{name} files={len(inputs)} sha256={digest} median_ms={statistics.median(times):.3f}")
        print("  ms:", " ".join(f"{t:.3f}" for t in times))


if __name__ == "__main__":
    main()
