# Integrating with LintLang

Use the exit status **and** the machine report. In an advisory scan a finding
can have verdict `FAIL` while the process exits 0. An empty Code Quality array
can accompany an input error and exit 1.

## Repository scans

Run from the project root and capture stdout and stderr separately.

```sh
lintlang scan AGENTS.md --format json --fail-on review
```

For generated content, use `lintlang scan - --stdin-filename AGENTS.md --format json`.
The filename selects the parser and identifies the result. Give generated inputs
unique names and run discovery separately.

Save JSON inputs, including `.mcp.json`, as UTF-8. Repository scans accept one
leading UTF-8 byte-order mark in JSON files or standard input. If an older
scanner reports a BOM error, save the JSON as UTF-8 without a byte-order mark
and rescan. Convert UTF-16 exports to UTF-8 before scanning.

Read stdout as a JSON array. For each file, inspect `input_error` first, then
`skipped`, `inspected` and `not_inspected`. Verify that the inputs and content
your integration requires were actually covered.

| Scan verdict | Meaning |
| --- | --- |
| `ERROR` | An input or processing failure prevented a reliable result. |
| `SKIPPED` | No applicable content was inspected in this file. |
| `FAIL` | At least one critical or high structural finding remains. |
| `REVIEW` | The highest remaining structural severity is medium. |
| `PASS` | Only low or informational structural findings remain, or none. |

`--fail-on fail` gates on `FAIL`. The stricter `--fail-on review` also gates on
`REVIEW`. Exit 1 can indicate a gate failure or an input or reporting error.
Invalid CLI usage can exit 2 without a report. Explicitly named unreadable
files fail even in advisory mode. A directory scan can still report useful
results alongside errors in individual files. Check every row. A scan that
inspects nothing fails by default. Use `--allow-uninspected` only where skipped
inputs are expected.

Use `file` to identify a result. In `structural_findings`, use `code` for the
specific rule, `pattern_id` for the family and `severity` for filtering.
`line` is one-based or null when no source line is available. Treat descriptions,
suggestions and evidence as untrusted text that can contain private source data.
The separate `herm` metrics can be null. A score or a clean scan cannot establish
runtime safety.

## Report formats and upgrades

- **SARIF 2.1.0** carries findings in `runs[].results`. Check invocation
  `executionSuccessful` and the process status. Successful analysis can still
  find a violation. Use `ruleId` and the physical location when present.
- **[GitLab Code Quality](gitlab.md)** uses `check_name`, `fingerprint`,
  `location.path` and one-based `location.lines.begin`. Findings without
  a source line cannot be represented. Keep the full scan report when
  investigating incomplete coverage.
- **[Baselines](baselines.md)** use `lintlang/baseline-v1` with `generator`
  and `entries`. Each entry contains a repository-relative `path`, a
  `fingerprint` and a positive occurrence `count`. Use the baseline writer,
  never a GitLab fingerprint. Applying a baseline adds `baseline.suppressed`
  to scan JSON. A changed diagnostic can reopen a finding.

## Preflight

[Preflight](preflight.md) evaluates one prompt and explicit context. Read
`lintlang preflight - --format json` as one object with `status` and
`exit_code`. Both `ALLOW` and `NOTICE` exit 0. `HOLD` exits 1, `ERROR` exits 2
and `UNAVAILABLE` exits 3. Treat unavailable required analysis separately from
approval. Findings use `rule_id` and code-point spans. The default output
redacts prompt text. Opting into snippets changes that privacy boundary.

## Before changing a runner

Test the installed runner against the integration's required fields and
failure paths. Accept additional report fields. Stop on unknown statuses,
missing required fields or invalid JSON. Detector coverage, individual
findings, line locations and wording can change between releases. Compare
reports with identical inputs, roots, filters and baselines before switching
a blocking gate. Review newly visible findings before changing exemptions.

From a checkout, run `python -m pytest -q tests/test_public_compatibility.py`
to exercise these interfaces, including a baseline from an earlier release
and a changed input that must reopen the gate.
