# Integrating with LintLang

Use the exit status **and** the machine report. In an advisory scan a finding
can have verdict `FAIL` while the process exits 0. An empty Code Quality array
can accompany an input error and exit 1.

## Stability in 1.x

[Try RC2 alongside 0.10.0](../.github/releases/v1.0.0rc2.md) before
changing a blocking gate. These commitments start with stable 1.0.0.
Release candidates can change before the stable release.

| Interface | What stays compatible across 1.x |
| --- | --- |
| CLI | Both `lintlang` and `python -m lintlang`, documented commands, full option names and documented argument forms, default advisory scan behavior and documented exit semantics. |
| Python | Exports in [lintlang](../src/lintlang/__init__.py), [lintlang.preflight](../src/lintlang/preflight/__init__.py) and [lintlang.instructions](../src/lintlang/instructions.py) listed in their `__all__`. Existing public calls, including keyword arguments, documented result attributes and enum values keep working. |
| Scan reports | The [JSON array and fields](#repository-scans), their types and meanings, verdicts, severity names, one-based source lines and the [SARIF and GitLab mappings](#report-formats-and-upgrades). A rule code never acquires an unrelated meaning. |
| Baselines | Valid `lintlang/baseline-v1` inventories stay readable. Acknowledgements remain limited to matching identities and occurrence counts. Errors and HERM scores are never suppressed. |
| Preflight | The [v1 result contract](../src/lintlang/preflight/schema/preflight-result.v1.schema.json), statuses, exit codes, default redaction, zero-based half-open code-point spans and notice-only treatment of heuristic findings. |
| Coverage | The `coverage` JSON object reports a static estimate. Both `PASS` and `REVIEW` exit 0. Input errors exit 1. Parser errors and incompatible options exit 2. |

**How releases evolve.** Patch releases fix defects. Minor releases can add
commands, optional parameters, rules and report fields where the schema
allows them. We document each deprecation, the replacement and the planned
removal in the [changelog](../CHANGELOG.md).
We keep the old interface through at least one subsequent minor release and
remove it only in a new major version. We document migration steps before
changing a default wire format or dropping a supported Python version.
[Security support](../SECURITY.md) applies to the latest stable release.

**Python support.** LintLang 1.0 requires Python 3.10 or later.
The [Linux CI matrix](../.github/workflows/ci.yml) covers Python 3.10 through
3.14. Check the package's `Requires-Python` metadata before upgrading.

**Windows.** SARIF and GitLab Code Quality use the resolved path relative
to the repository. Check paths and source lines when using drive aliases
or junctions. Windows PowerShell 5.1 can re-encode redirected JSON.
See [how to capture the original UTF-8 output](guide.md#work-with-scan-results).

**Baselines.** Python P1 now keeps integer thresholds at or above 2⁵³
exact. A finding can reopen if a previous scanner rounded its value.
[Compare the source](baselines.md) before accepting the finding again.

**What can move.** A fix can change which files are inspected, which rules
fire and whether a gate fails. Review the release notes for detector changes.
Expect repeatable verdicts and findings for the same version, options,
environment and input snapshot, including the Git index and referenced
files. Timing, terminal layout, Markdown wording, JSON key order, HERM
scores across versions and private implementation modules are outside the
contract. Preview features and separately distributed adapters have their
own support boundaries. Check the [integration guide](integrations.md)
before changing a runner.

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

## Replay the tool description sample

If you see `samples/bad_tool_descriptions.yaml: File not found`, the scanner
couldn't read the example. A standalone skill can include the command without
the repository's sample files.

1. Save [bad_tool_descriptions.yaml](https://raw.githubusercontent.com/hermes-labs-ai/lintlang/cdc8a88c1fb212a5384728ab0a2f5e4ca74107c9/samples/bad_tool_descriptions.yaml)
   in an empty directory. Open a terminal there.
2. Run the command below with [uv](https://docs.astral.sh/uv/). It may download
   LintLang 0.10.0. The scan runs locally and reads only the named sample.

   ```sh
   uvx --isolated --from lintlang==0.10.0 lintlang scan bad_tool_descriptions.yaml
   ```

3. Look for ten findings across five tools and a system prompt. The critical
   finding (`H1.1`) points to `process_ticket` at line 34. Its description is empty.
4. In your copy, replace the empty string on line 35 with
   `"Update an existing support ticket by ticket ID after a reviewer approves the change."`
   Save the file and run the same command again.

The critical finding disappears. Nine findings remain, including a high
severity `H2` on the system prompt. Both scans report `FAIL`. Without `--fail-on`,
the command is advisory and exits 0 for both scans. A missing file still
produces `ERROR` and exits 1.

A reviewer can repeat the edit from the original sample. For example, a
review note for this public exercise could say

> LintLang 0.10.0 · 10 → 9 findings · H1.1 resolved · H2 still open.
> [Repeat the sample edit](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/compatibility.md#replay-the-tool-description-sample)

## Compare files after a bundled audit

Two files can pass individual checks and still contradict each other.
Even with a newer scanner, comparing them requires `--orchestration`.

Look for the version in your installed `lintlang-audit/SKILL.md`. The copies in
[Agentic Awesome Skills 18.8.0](https://github.com/sickn33/agentic-awesome-skills/blob/2642ad94794e46a60f83074047bf3aaf38b282a3/skills/lintlang-audit/SKILL.md)
and [OpenCode Skills Collection 5.0.0](https://github.com/FrancoStino/opencode-skills-collection/blob/ead7e7bc0d35cb1f2c2b740079d4e3ef29fbe4ee/bundled-skills/lintlang-audit/SKILL.md)
both select CLI 0.8.0. That version reports `unrecognized arguments: --orchestration`.
Updating the CLI on your PATH alone can leave the skill using its pinned runner.

For a separate comparison, run this from the directory containing the two files.
[uv](https://docs.astral.sh/uv/) may download the pinned package. This leaves
your installed skill unchanged.

```bash
uvx --isolated lintlang==0.10.0 scan --orchestration AGENTS.md CLAUDE.md
```

To reproduce the check, create both files in an empty directory with
`# Instructions` on line 1. On line 2 of each file, put the instruction
shown below. Run the command for the first row, change only `CLAUDE.md`, then
run it again for the second row.

| AGENTS.md | CLAUDE.md | Result with the command above |
| --- | --- | --- |
| Always run tests. | Never run tests. | `REVIEW` on AGENTS.md, `PASS` on CLAUDE.md |
| Always run tests. | Always run tests. | Two `PASS` verdicts |

Look for `2 of 2 inputs inspected`. The summary abbreviates `REVIEW` as `REV`.
The first pair produces one `O1` at `AGENTS.md:2 vs CLAUDE.md:2`. Read both
lines before deciding which to change. The rule looks for direct opposites
with the same action and can miss paraphrases. Both examples exit 0 in advisory
mode.

To see that limit, put `Always keep the original trace.` in `AGENTS.md` and
`Never keep the original trace.` in `CLAUDE.md`. The same scan reports O1.
Change only `keep` to `retain` in `CLAUDE.md`. Both files now show `PASS`
even though the instructions still conflict. Check which actions each file
requires or forbids before relying on the result.

## Compare reports without pasting source

To ask someone about a conflict without quoting your instructions, run
this in Bash from the folder containing `AGENTS.md` (A) and `CLAUDE.md` (B).
It needs [uv](https://docs.astral.sh/uv/) and [jq](https://jqlang.org/).
uv may download LintLang 0.10.0. The scan and filtering run locally.

```bash
(
  set -o pipefail
  if [[ ! -f AGENTS.md || ! -f CLAUDE.md || AGENTS.md -ef CLAUDE.md ]]; then
    echo 'This comparison needs two distinct instruction files.' >&2
    exit 1
  fi
  summary=$(
    uvx --isolated lintlang==0.10.0 scan --orchestration AGENTS.md CLAUDE.md --format json |
      jq -es '
        if length == 1 and (.[0] | map(.file) == ["AGENTS.md","CLAUDE.md"] and
            all(.[]; .input_error == null and .skipped == null and
                .not_inspected == [] and .inspected.instructions == 1 and
                (.verdict == "PASS" or .verdict == "REVIEW" or .verdict == "FAIL")))
        then .[0] | map({
          label: (if .file == "AGENTS.md" then "A" else "B" end),
          verdict, inspected: {instructions: .inspected.instructions}, not_inspected,
          structural_findings: [.structural_findings[] |
            if .code == "O1" then {code, severity, location: "A vs B"}
            else {code, severity} end]
        })
        else error("Check both instruction files locally before comparing reports.") end'
  ) && printf '%s\n' "$summary"
)
```

If no summary appears, run the [plain comparison](#compare-files-after-a-bundled-audit)
locally to check the inputs.

Read the JSON before sharing it. It shows which rules fired and how often.
For this pair, it replaces each cross-file O1 location with `A vs B`.
Keep the full report and terminal diagnostics private. Even a finding's
`description` can repeat your instructions. Use this command as written
with the pinned scanner. It only handles this pair of inputs. If asked for
wording, use a synthetic example.

For a before-and-after comparison, run it again after the edit. Only use
the two JSON arrays if both commands succeeded. Label them **Before** and
**After**. Try this question with the
[Claude Directory plugin](https://github.com/hermes-labs-ai/lintlang/blob/main/integrations/claude-code/README.md#choose-a-claude-plugin)
or a teammate.

> Both runs used LintLang 0.10.0 with A and B checked together.
> O1 marks a conflict across these two files.
> Which findings changed? What can we tell without the underlying text?

A single `O1` under A involves both files even when B shows `PASS`.
If it disappears on the second joint scan, the scanner no longer reports
that pattern. Read both instructions locally to decide whether they agree.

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
Validate against the schema packaged with the installed scanner. Its
`engine_version` and `rule_bundle_version` are separate from the package
version. Recompute a correction with the current engine before applying it.

## Before changing a runner

Test the installed runner against the integration's required fields and
failure paths. Accept additional scan JSON fields. Stop on unknown statuses,
missing required fields or invalid JSON. Detector coverage, individual
findings, line locations and wording can change between releases. Compare
reports with identical inputs, roots, filters and baselines before switching
a blocking gate. Review newly visible findings before changing exemptions.

From a checkout, run `python -m pytest -q tests/test_public_compatibility.py`
to exercise these interfaces, including a baseline from an earlier release
and a changed input that must reopen the gate.
