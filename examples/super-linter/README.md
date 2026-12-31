# Check agent instructions with Super-Linter

Run the LintLang hook through Super-Linter's built-in pre-commit runner. The
[configuration](pre-commit-config.yaml) pins LintLang 1.0.1 and fails for
high or critical findings. Other findings are printed for review. The
`--show-all` argument keeps every location in the log. The 1.0 hook also
selects `AGENTS.override.md`, which the 0.10.0 hook skipped.

## Add it to the existing job

Add the example's repository entry to the pre-commit configuration your
Super-Linter step reads. If you're adding the first hook, save the example as
`.github/linters/.pre-commit-config.yaml`. Super-Linter 9.0.0 reads this
location by default. If your job sets `LINTER_RULES_PATH` or
`PRE_COMMIT_CONFIG_FILE`, use the configured directory and file name.

Keep the existing validation settings and enable pre-commit according to
how the job selects linters:

| Existing settings | Adjustment |
| --- | --- |
| All linters enabled by default | Leave `VALIDATE_PRE_COMMIT` unset. |
| Only explicit `VALIDATE_...: "true"` entries | Add `VALIDATE_PRE_COMMIT: "true"` alongside the current entries. |
| Only explicit `VALIDATE_...: "false"` entries | Remove `VALIDATE_PRE_COMMIT: "false"` if present. |

Adding one `true` to a job with default selections would turn the job into
an allowlist. Mixing `true` and `false` validation entries makes Super-Linter
fail its setup.

## See a finding and repair it

In a test branch, copy the
[broken skill](../real-world/skill-empty-description/fixtures/broken/release-notes-drafter/SKILL.md)
to `skills/release-notes-drafter/SKILL.md` and open a pull request. The
Super-Linter job reports `H1.1` at line 3 in the pre-commit output and fails.
Replace the file with the
[fixed skill](../real-world/skill-empty-description/fixtures/fixed/release-notes-drafter/SKILL.md)
and push again. The LintLang check passes. Installing the pinned hook can
download its Git repository and Python dependencies on the first run.

In a changed-file GitHub Actions workflow, keep full checkout history
(`fetch-depth: 0`). Super-Linter 9.0.0 gives pre-commit the pull request merge
base and head refs. The hook selects changed agent-instruction files from
those refs. With `VALIDATE_ALL_CODEBASE: "true"`, pre-commit checks all tracked files
that match its hooks. Changing only the hook configuration can produce a
skip in a changed-file run. Include a matching test file to verify the
installation.

## Reproduce a check or update the pin

From the repository root, run this with pre-commit installed:

```sh
pre-commit run lintlang --config .github/linters/.pre-commit-config.yaml --files skills/release-notes-drafter/SKILL.md
```

Change that config path if your workflow uses another location. Super-Linter
9.0.0 can check all matching files in its local Docker mode even when the
GitHub Actions job selects changed files. Use pre-commit with explicit
`--from-ref` and `--to-ref` values to reproduce that range locally. A skipped
hook means its file selector found no matching input. Super-Linter's global
file filters do not set the pre-commit hook's file scope. Narrow it with the
hook's `files` or `exclude` settings. In a project using pre-commit locally,
point `pre-commit install --config` and manual runs at the same file.

Remove `--fail-on, fail` from the hook's `args` for advisory findings. Input errors still fail
with the pinned scanner. If a finding appears without failing your existing
job, check whether it sets `DISABLE_ERRORS` or continues the Actions step on
failure. To update LintLang, change only the hook's `rev` to a reviewed release
commit and rerun the broken and fixed examples.

[Super-Linter configuration and selection rules](https://github.com/super-linter/super-linter/blob/v9.0.0/README.md#configure-super-linter)
