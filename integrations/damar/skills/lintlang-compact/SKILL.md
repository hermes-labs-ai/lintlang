---
name: lintlang-compact
description: Check named agent instruction files with LintLang for malformed skill headers, missing retry limits or conflicting directives. Use on request for a local static audit.
license: Apache-2.0
---

# Check the requested files

Use only the regular text files the user names. If none are named, ask for paths.
Skip directories, symlinks and repository discovery. Leave all files unchanged.
For a conflict check, ask for at least two Markdown instruction files.

The scanner can quote file text in JSON and diagnostics. Run it only on
public or synthetic files cleared for the current tools and model. For
private files or uncertain permissions, stop before opening or scanning
anything. Give the user the fixed examples to run locally in a private
terminal. Ask only for verdicts and rule codes if they want help.

## Choose one runner

Run `lintlang --version`. If it prints `lintlang 0.10.0` and succeeds, use
`lintlang`. Otherwise, with permission to fetch the package, check
`uvx --from lintlang==0.10.0 lintlang --version`. Require the same version and
success. For that runner replace the leading `lintlang` in the commands below
with `uvx --from lintlang==0.10.0 lintlang`. If neither is available, stop
and report the missing prerequisite. Scanning itself works offline.

## Run once

Pass each path as one literal argument after `--` in an argument array.
The examples show fixed filenames. Never interpolate paths into shell
commands. If the tool only accepts shell text, stop and give the user
the fixed examples to adapt locally.
For an individual check, use the first command. To compare instructions,
pass all requested files together with the second command.

```text
lintlang scan --format json -- "SKILL.md"
lintlang scan --format json --orchestration -- "AGENTS.md" "CLAUDE.md"
```

If the user requests a CI gate, insert `--fail-on fail` before `--` for
high or critical findings, or `--fail-on review` to include medium findings.

## Read the evidence

Check for a JSON array containing a result for every requested file. If the
command fails without usable results, report that the check was incomplete.
Read each row before interpreting the exit code.

- An `input_error` or `ERROR` means that input could not be checked.
- `SKIPPED` means no content was inspected. Mention any other coverage gaps.
- `FAIL` means a high or critical finding. `REVIEW` means a medium finding
  with no higher severity. `PASS` allows low findings.
- An advisory scan can exit zero with findings. A gated exit of one can
  reflect either a threshold violation or an input error.
- A direct contradiction can appear as `O1` on just one row. Use its location
  to identify both lines. A pair of separate scans cannot test this.

Report the runner version, verdicts, finding codes and locations without
quoting private text. Explain what the static check missed or could not
establish. A pass cannot establish that an agent will follow the instructions.
