# Add LintLang to Trunk Check

Run your agent-instruction review alongside your other Trunk linters. The
[starter configuration](trunk.yaml) uses Trunk 1.29.0 and installs LintLang
0.10.0 through Trunk's Python runtime.

## Try it in a scratch repository

Install the [Trunk CLI](https://github.com/trunk-io/docs/blob/main/code-quality/overview/cli/getting-started/install.md).
Save [trunk.yaml](trunk.yaml) as `.trunk/trunk.yaml` in a fresh Git
repository. Copy the
[broken skill](../real-world/skill-empty-description/fixtures/broken/release-notes-drafter/SKILL.md)
to `skills/release-notes-drafter/SKILL.md` and commit both files in the
scratch repository. From the repository root, run:

```sh
TRUNK_TELEMETRY=off trunk check --all --filter=lintlang --no-fix --print-failures
```

The first run can download the configured plugin, Python and LintLang. Trunk
reports `lintlang/H1.1` at line 3 and exits 0 with the advisory threshold.
Replace the skill with the
[fixed revision](../real-world/skill-empty-description/fixtures/fixed/release-notes-drafter/SKILL.md).
Run the same command again to see the finding clear.

## Use it in an existing project

Merge the Python runtime entry, the `lintlang` tool and linter entries, the
named file selector, and the threshold into your existing `.trunk/trunk.yaml`.
Keep your other plugins and linters. The selector covers `AGENTS.md`,
`SKILL.md` and `agent.yaml`. Add only the names your project uses. Put the
LintLang threshold after any broader matching threshold, since Trunk uses
the last match.

Run your normal `trunk check` after edits. To inspect changed instruction
files and show findings whose source lines are outside the diff, run:

```sh
TRUNK_TELEMETRY=off trunk check --filter=lintlang --no-fix --print-failures --show-existing
```

For a blocking check, set the LintLang threshold to `medium` and use the
first-run command with `--all`. It fails for medium and higher findings in
matching files, including unchanged ones. A changed-file run can report a
finding on an unchanged line as existing and still exit 0, even with
`--show-existing`. The scanner command stays advisory so Trunk can read
its SARIF and apply the threshold. An unreadable or malformed matching
input fails even under `level: none`.

If Trunk skips a file, verify that Git tracks it and that the file name is in
the selector. To diagnose a tool failure, open the report named under
**Failures** or reproduce the scan from the project root with
`uvx --isolated lintlang@0.10.0 scan -- AGENTS.md`, substituting the
reported path.

[Trunk custom linters](https://github.com/trunk-io/docs/blob/main/code-quality/overview/linters/custom-linters.md)
