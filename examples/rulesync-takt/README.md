# Run LintLang as a TAKT machine check

Use [Rulesync](https://rulesync.dyoshikawa.com/tools/takt.html#machine-checks)
to generate a [TAKT machine check](https://github.com/nrslib/takt/blob/v0.80.0/docs/workflows.md#external-machine-checks-machine_checks)
that scans the root `AGENTS.md` after the work phase of a named agent step.
TAKT runs LintLang directly and can stop the workflow even when the agent says
the work is complete. The check fits a TAKT project that already uses Rulesync
to manage its agent configuration.

## Try the check

Use [Rulesync v47.0.0](https://github.com/dyoshikawa/rulesync/releases/tag/v47.0.0),
[TAKT 0.80.0](https://www.npmjs.com/package/takt/v/0.80.0), and
[LintLang 0.10.0](https://pypi.org/project/lintlang/0.10.0/) on PATH.
TAKT requires Node 22.22.0 or later. The replay also uses Python 3 and Git.
From the LintLang checkout, run the example:

```sh
python3 examples/rulesync-takt/replay.py
```

The replay runs the released host and scanner in a disposable repository.
TAKT's mock provider completes the fixture step without model credentials or
inference. The replay checks the command approval, the failing instruction,
and the repaired instruction:

| Control | TAKT result |
| --- | --- |
| Project command approval absent | Exit 1 before executing the check |
| Approval present and `Retry until it succeeds.` in `AGENTS.md` | Exit 1 after one required check failure. LintLang reports H2. |
| Approval present and the retry limited to two attempts | Exit 0 after the machine check and workflow pass |

## Add the check to an existing project

1. Copy [lint-agent-instructions.md](lint-agent-instructions.md) to
   `.rulesync/checks/lint-agent-instructions.md` in your project.
   Set `takt.steps` to the name of the editable TAKT workflow step
   that owns instruction changes. Change `AGENTS.md` in the command
   if another explicit path is the project's canonical instruction file.
2. From the project root, run `rulesync generate --targets takt --features checks`.
   Review the generated command definition at
   `.takt/checks/rulesync/lint-agent-instructions.yaml` and the step binding in
   `.takt/config.yaml`. That binding should use `rulesync/lint-agent-instructions`.
3. Review the project's command checks, then add the following opt-in to
   `.takt/config.yaml`, merging it into an existing `workflow_machine_checks`
   block when present.

   ```yaml
   workflow_machine_checks:
     custom_scripts: true
   ```

   This setting permits configured command machine checks in the project.
   Use it in a trusted checkout with reviewed definitions. Rulesync leaves
   the decision to the project owner.
4. Run the TAKT workflow normally. Ensure the process running TAKT can
   resolve `lintlang` on PATH inside the worktree. Re-run Rulesync generation
   whenever the canonical check changes. If you commit generated output,
   `rulesync generate --targets takt --features checks --check` can check
   that those files are current.

The template always checks its named input when the selected editable step
runs. It uses `--fail-on fail` to block high and critical findings. The
required check aborts after one failed attempt, so fix the instruction and
rerun the workflow. TAKT writes machine check summaries under
`.takt/runs/<run>/machine-checks/summary.json`. The summary points to the
scanner's output. Failure diagnostics can include source excerpts from
LintLang findings, so review the artifacts before sharing them.

If the check does not run, inspect `takt.steps` and the matching workflow
step name. If TAKT reports the command is disabled, review the generated
definition and the project setting in step 3. For a scanner error, run
`lintlang scan AGENTS.md --format json --fail-on fail` from the same worktree
to distinguish an input error from a finding. This check covers the named
instruction file. Evaluate the agent's behavior with separate runtime tests.
