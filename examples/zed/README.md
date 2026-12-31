# Check agent instructions in Zed

Use [Zed project tasks](https://zed.dev/docs/tasks) on macOS or Linux to scan the
saved instructions you are editing, then scan recognized instruction files
before committing.
These tasks display results in Zed's terminal. The scanner runs locally with
no model calls and leaves input files unchanged.

## Set up the tasks

1. Install LintLang 1.0.1 with [uv](https://docs.astral.sh/uv/getting-started/installation/).

   ```sh
   uv tool install lintlang==1.0.1
   lintlang --version
   ```

2. Open your project folder in Zed. Copy [the task file](.zed/tasks.json) to
   `.zed/tasks.json` at the project root. If you already have tasks, add the
   two entries to the existing array. Zed's command palette action
   **zed: open project tasks** opens that file.
3. Open and save the project's `AGENTS.md`. Run **task: spawn**, then choose
   **LintLang: Scan current file**. Read the verdict and any rule codes,
   locations, and suggestions in the task terminal.

## Try a finding and clear it

In a temporary project, save this as `AGENTS.md`, then run the current-file
task:

```markdown
# Instructions

Reply only in JSON.
Reply only in Markdown.
```

Look for `H6` in the terminal. Remove the Markdown instruction, save, and
run **task: rerun** from the command palette. The report should clear the
format conflict. When switching to a different file, use **task: spawn** to
pick up the new file path. By default, Zed reruns with the original task context.

## Use it in a project

- Run **LintLang: Scan current file** after saving any instruction file you
  want to check, such as `AGENTS.md`, `SKILL.md`, or a Zed `.rules` file.
  The task appears when you have an on-disk file open. It reads `.rules`,
  `.cursorrules`, and `.clinerules` as text. A report for one of those files
  appends `.txt` to the displayed path to select LintLang's text parser.
- Run **LintLang: Scan worktree instructions** to check recognized
  instruction files in the active worktree. Save any edits you want included
  first. See `lintlang scan --help` for the discovery list.
  [Zed loads project instructions in priority order](https://zed.dev/docs/ai/instructions).
  If it loads a file outside the discovery list, open that file and use the
  current-file task.
- LintLang 1.0 leaves low-severity findings out of the terminal report. It
  shows at most five findings of one kind and 12 in total. Add `--show-all` to
  a task to see every finding and location.
- Findings are advisory. A task can finish successfully while the report
  shows `REVIEW` or `FAIL`. Missing files, empty discovery, and invalid input
  fail the task. Read the report before interpreting Zed's completion status.

If Zed cannot find `lintlang`, check `lintlang --version` in Zed's terminal.
Add the directory printed by `uv tool dir --bin` to your login-shell PATH and
reopen the project. You can also replace the `lintlang` invocations in
`command` with the absolute executable path. Shell-quote the new path in
the current-file task and leave its other arguments in place. Remove the
two entries from `.zed/tasks.json` to uninstall.
