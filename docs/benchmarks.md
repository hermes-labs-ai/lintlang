# Scanner benchmarks

Run `python scripts/benchmark.py` in the development environment from the
repository root. The script prints individual times, a median per batch in
milliseconds and a SHA-256 digest of each batch's verdicts and scan results.
The benchmark uses only local inputs.

## Reproduce the RC comparison

Use the same machine, interpreter, dependencies, script and fixtures for both
runs. The following POSIX shell example needs the baseline commit in local Git
history. The `--source` option imports Python code, so use a trusted revision.

```sh
baseline=$(mktemp -d)
git archive d86b8879f3eaeddbebc705d425f264b429dfcca9 src | tar -xf - -C "$baseline"
PYTHONHASHSEED=0 python scripts/benchmark.py --source "$baseline/src"
PYTHONHASHSEED=0 python scripts/benchmark.py
```

Compare the three digests first. Investigate any mismatch before interpreting
timings. The script rejects skipped inputs, input errors, missing structural
rules across the samples and changes between repeated scans. The Markdown
batch also checks a clean control and four individual defects. Each defect
must produce exactly its expected rule, in order H2, H4, H5 and H6.

## What changed

The scanner now defers scope analysis until a detector needs it, skips
inapplicable prompt checks and checks for competing format names before
matching the full output grammar. YAML parsing reuses the syntax tree for
source locations when construction preserves that tree.

| Batch | d86b887 | RC candidate | Time reduction |
| --- | ---: | ---: | ---: |
| 12 repository samples spanning YAML, JSON, text prompts and Python | 29.982 ms | 17.618 ms | 41.2% |
| 5 generated Markdown guides of 32 sections each | 43.835 ms | 17.723 ms | 59.6% |
| 100 short generated prompts | 25.088 ms | 11.334 ms | 54.8% |

These observations used macOS arm64, CPython 3.12.13 and PyYAML 6.0.4.
All three digests matched between revisions. Each batch had one warm-up
followed by 11 timed repetitions. Use `--repeat 31` for more observations.
Repeat in reverse order to check for load or thermal effects.

The timer covers in-memory `scan_source` calls including parsing, scoring,
detection and source location mapping. It excludes interpreter startup,
fixture loading, report serialization, result checks and directory discovery.
Timings describe these inputs on this machine. Measure your own repository
separately for end-to-end CI planning.
