# Check agent instructions in Orca worktrees

Open an **Instruction check** terminal alongside your agent in each new local Git worktree. LintLang checks the instruction files present in that checkout and prints its report in the terminal. Save the same command as an Orca Quick Command to run it again after editing.

## Install and try it

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) on the machine running the Orca worktree. In an Orca terminal, run the command below once with network access to prepare the pinned scanner in uv's cache. It should print `lintlang 1.0.1`.

   ```bash
   uvx --from lintlang==1.0.1 lintlang --version
   ```

2. Try a [known broken and repaired skill](../../examples/real-world/skill-empty-description/) in a local checkout of LintLang. Run these commands from its repository root. The first report flags the empty skill description and the second reports `PASS`.

   ```bash
   uvx --offline --from lintlang==1.0.1 lintlang scan --show-all --discover examples/real-world/skill-empty-description/fixtures/broken
   uvx --offline --from lintlang==1.0.1 lintlang scan --show-all --discover examples/real-world/skill-empty-description/fixtures/fixed
   ```

3. If your Git repository has no root `orca.yaml`, copy the [example](orca.yaml) there. If the file exists with an empty or missing `defaultTabs` list, add both tabs from the example and preserve all other settings. If the list already has entries, append only **Instruction check** and keep the existing first tab for the agent. Commit the change on the branch you use to create worktrees.
4. In Orca, create a local worktree from that branch with setup commands enabled. Review and approve the shared command when Orca asks. Open the **Instruction check** tab to see the inspected paths, finding locations, and verdict.

## Run after an edit

In **Settings → Quick Commands**, add a **Terminal Command** named **Check agent instructions** with **Project** scope. Give it the command below. Choose it from the worktree's **Quick Commands** menu after editing instructions or before handing the worktree to another agent.

```bash
uvx --offline --from lintlang==1.0.1 lintlang scan --show-all --discover .
```

The scan reads recognized instructions such as `AGENTS.md`, `CLAUDE.md`, `GEMINI.md` and `SKILL.md`. It runs locally without changing files or calling a model. A `REVIEW` or `FAIL` verdict calls for human inspection. Findings are advisory with the commands above. If you need an enforced merge check, use a separate [CI gate](../../docs/github.md) with `--fail-on`.

## Troubleshooting

- **Tab missing or command skipped.** The tab template applies to newly created worktrees. Check that the worktree branch contains `orca.yaml`, **Command source & orca.yaml** includes the shared configuration, and setup is allowed. Use the Quick Command for existing worktrees. [Orca worktree configuration](https://api.onorca.dev/docs/model/orca-yaml)
- **`uvx` is missing or cannot resolve the package offline.** Check `uvx --version` in the Orca terminal and repeat the first setup command with network access. Keep the pinned version in the Quick Command and `orca.yaml` in sync when upgrading. [Orca terminal setup](https://api.onorca.dev/docs/terminal)
- **No input was inspected.** Run from the intended worktree root and check that it contains a recognized file. For a custom filename, replace `--discover .` with its explicit path. [LintLang scan contract](../../docs/compatibility.md)
