# Lint agent instructions in T3 Code

Import the project action in [`t3.json`](t3.json) to check the instruction
files in the checkout your T3 thread is using. It runs LintLang 1.0.1's local
discovery scan for files such as `AGENTS.md`, `CLAUDE.md`, and `SKILL.md`.
The scan reads files on disk and prints its findings in the action terminal.

## Install and run once

1. [Install uv](https://docs.astral.sh/uv/getting-started/installation/) on the
   machine that runs the T3 Code server and make `uvx` available on that
   server's PATH. The first run may download Python and the pinned package.
2. Copy the example `t3.json` to your project root. If you already have one,
   add the example object to its existing `scripts` array. In a multi-repo
   project, use the top-level project folder's file.
3. Open the project in T3 Code. In a thread's **Actions** menu, select
   **Lint agent instructions** under **From t3.json** to import it. You can
   also manage imported actions in **Settings → Projects → Actions**.
4. Open a thread for the checkout you want to inspect and run
   **Lint agent instructions** from the thread details panel or command palette.
   The terminal shows which files were inspected, the verdict, and any rule IDs.

For a first run with known output, use a disposable project and copy
[`fixtures/broken/release-notes-drafter/`](../../examples/real-world/skill-empty-description/fixtures/broken/release-notes-drafter/)
into its `skills/` directory. Run the action to see the H1 finding for the
empty description. Replace that skill with the
[fixed version](../../examples/real-world/skill-empty-description/fixtures/fixed/release-notes-drafter/)
and run again to see it pass.

## Run when a worktree thread settles

T3 Code 0.1.16 runs the first enabled settle action for a project. If your
project already uses a settle action, keep LintLang manual or add the scan
command after the existing action's steps.

Otherwise, edit the imported action and enable **Run in the thread's worktree
when the thread settles**. To share that default, add `"runOnSettle": true`
to the object in `t3.json` before importing it. T3 runs the action in the
thread's worktree and skips it in the main checkout. Successful settle
actions close their terminal. A finding at MEDIUM or higher exits with code 1
and keeps the terminal open for inspection, as do errors such as an empty
discovery. You can use the manual action in a main-checkout thread.
LintLang 1.0 also discovers `AGENTS.override.md` and reports more tool schema
problems, so a checkout that passed with 0.10.0 can now exit 1.
See the [T3 project actions documentation](https://t3.codes/docs/t3-json).

If the action cannot find `uvx`, check `uvx --version` in a T3 terminal
on that environment. Restart the T3 server after updating its PATH. For
offline use, install `lintlang==1.0.1` ahead of time and change the command
to `lintlang scan --discover . --fail-on review --show-all`. Add a path after the scan
options to include a nonstandard instruction filename, or use
[`.lintlangignore`](../../docs/compatibility.md#repository-scans)
to skip directories you don't want the discovery scan to inspect.

To remove the workflow, delete the imported action in T3 and remove its
object from `t3.json`.
