# Check agent instructions with mise

Use [mise](https://mise.jdx.dev/) to install the same LintLang version in
each developer checkout and run the check with one task. The
[`pypi:` backend](https://mise.jdx.dev/dev-tools/backends/pypi.html) installs
the published scanner with uv and gives it a private Python interpreter.

## First run

With mise 2026.12.7 or later, copy [`mise.toml`](mise.toml) into the project
root. If your repository already has a mise configuration, merge the two
tool entries and the `lint:instructions` task into it. Use your project's
existing uv pin if it supports the PyPI backend.

Review the file and run the following from the project root.

```sh
mise trust
mise install
mise exec -- lintlang --version
mise run lint:instructions
```

The example installs LintLang 1.0.1. A fresh install downloads uv, the
private Python interpreter, and the scanner and its dependencies.

To try the gate, save this in an `AGENTS.md` file in a disposable checkout.

```markdown
# Instructions

Reply only in JSON.
Reply only in Markdown.
```

The task reports H6 and exits 1 because `--fail-on review` includes
medium-severity findings. Remove the Markdown instruction and rerun
`mise run lint:instructions` for a pass. Empty discovery and invalid input
also fail the task. Edit the scan arguments if your project needs to name
other instruction files explicitly.

## Run it after edits

Run `mise run lint:instructions` from the checkout after changing instructions.
After installing the pins, run `MISE_OFFLINE=1 mise run lint:instructions`
to repeat the check offline.

Commit the project configuration so teammates get the same scanner version.
Update the LintLang pin and rerun `mise install` when upgrading it.
LintLang 1.0 also discovers `AGENTS.override.md`, and more tool schema and retry
problems can be reported. A project that passed with 0.10.0 can fail here,
so compare both reports before you change an existing pin. If a bare
`lintlang` resolves to a different version in your shell, check the project
version with `mise exec -- lintlang --version`.

## If a new pin fails to lock

A release inside your team's minimum release age can install by exact
version while `mise lock` warns that its PyPI dependency graph is unavailable.
Run `mise lock --check` to catch the missing graph before a locked install.
Once the release meets your policy, run `mise lock --upgrade` and
`mise lock --check` again. Commit the
[dependency sidecars](https://mise.jdx.dev/dev-tools/backends/pypi.html#dependency-locking)
alongside `mise.lock`.
