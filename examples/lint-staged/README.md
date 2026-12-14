# Check staged agent instructions with lint-staged

Add LintLang to an existing [lint-staged](https://github.com/lint-staged/lint-staged)
hook to check instruction changes before they are committed. The example
selects `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, and `SKILL.md` at any depth,
plus GitHub Copilot instructions under the root `.github` directory.

## Setup

1. Install LintLang 0.10.0 with [uv](https://docs.astral.sh/uv/getting-started/installation/)
   and confirm that the executable is on the hook's PATH.

   ```sh
   uv tool install lintlang==0.10.0
   lintlang --version
   ```

2. Copy both entries from [the example configuration](.lintstagedrc.json)
   into your existing lint-staged configuration. For a project with no
   existing configuration, put the file at the repository root.
3. Run the project's lint-staged command to try the configuration. The
   rest of this guide assumes lint-staged 17.7.0 is installed in the project
   and uses the default Git staging mode. If you need to install this
   version, use Node.js 22.22.1 or newer and run
   `npm install --save-dev --save-exact lint-staged@17.7.0`.

   ```sh
   npx --no-install lint-staged --verbose
   ```

If the existing pre-commit hook already runs lint-staged, committing will
run the new task. In an existing Husky setup without that command, add
`npx --no-install lint-staged` to `.husky/pre-commit` and keep the other hook
commands. If a formatter writes the same instruction files, put the
formatter before LintLang in a task array for those files and exclude them
from the separate formatter task. lint-staged can run overlapping glob
tasks concurrently.

## First run and rerun

In a disposable Git project with an initial commit, save the following as
`AGENTS.md` and stage it with `git add AGENTS.md`.

```markdown
# Instructions

Reply only in JSON.
Reply only in Markdown.
```

Run lint-staged. The task fails with an H6 finding. Remove the Markdown
instruction, stage the corrected file, and rerun lint-staged. The task
should pass. Copying this text into an ordinary `README.md` does not select
it for LintLang.

## What runs on commit

lint-staged appends the matching file paths to the command. Keep the
trailing `--` and leave file arguments to lint-staged. With default
settings, lint-staged temporarily hides unstaged edits to partially staged
files and restores them after running tasks. Stage a fix before retrying.
Unrelated staged files leave the LintLang task idle.

The example blocks `REVIEW`, `FAIL`, and input errors. Change `review` to
`fail` to block only high and critical findings, or remove
`--fail-on review` and use `--verbose` for advisory output. Input errors
still fail the task. If a GUI Git client cannot find LintLang, check its
hook environment or configure the executable's absolute path. Remove the
LintLang entries from the lint-staged configuration to uninstall.
