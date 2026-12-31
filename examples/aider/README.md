# Check instruction edits in Aider

Aider can run LintLang after editing project instructions. The example passes
only files named `AGENTS.md`, `CONVENTIONS.md`, or `SKILL.md` to LintLang.
The check skips other Markdown files. Aider keeps its usual linters
for programming languages. [Aider linting](https://aider.chat/docs/usage/lint-test.html)

## Set up one project

Use a POSIX shell and install the two tools into separate environments. The
example was verified in Aider 0.86.2 with Python 3.12 and LintLang 0.10.0. The
lint script gives the same finding and exit codes with LintLang 1.0.1.

```bash
uv tool install --python 3.12 'aider-chat==0.86.2'
uv tool install --python 3.12 'lintlang==1.0.1'
aider --version
lintlang --version
```

From this example, copy [aider.conf.yml](aider.conf.yml) to `.aider.conf.yml`
in your project's Git root. Copy
[lint-aider-instructions.sh](lint-aider-instructions.sh) to
`scripts/lint-aider-instructions.sh` in the same project. Merge the sample
settings into an existing config. Aider uses one command per language, and a
lint command without a language takes precedence over specific commands.

## Try a finding and repair it

From the root of a disposable Git project with the two files above, create a
sample convention:

```bash
printf '# Conventions\n\nRetry until it succeeds.\n' > CONVENTIONS.md
aider --lint CONVENTIONS.md
```

In your configured Aider session, the scan prints a critical H2 finding for the
unbounded retry. Decline Aider's offer to fix the finding if you want to edit the
file yourself. Replace the instruction with
`Retry at most twice. Stop and report the failure after the second attempt.`
and repeat the command. The repair clears the diagnostic.

## Use it during edits and in CI

Start Aider as usual. After Aider edits a matching Markdown file, it runs the
check and prints the report. LintLang 1.0 leaves low-severity findings out of
that report unless you add `--show-all` to the script. A high or
critical finding or an input error makes the scanner return nonzero and can
trigger Aider's offer to repair the file.

Use `/lint` to repeat the check on files currently open for editing, or on
dirty files when none are open. A file added through `read:` supplies context.
To lint that file directly, run LintLang on its path. Accepting a repair can
send diagnostics to Aider's configured model.
[Aider in-chat commands](https://aider.chat/docs/usage/commands.html)

Aider 0.86.2 can exit zero from `aider --lint` after printing a finding. In CI,
call LintLang directly with the files that should block the check:

```bash
uvx --from lintlang==1.0.1 lintlang scan --fail-on fail -- CONVENTIONS.md
```

The shell command returns nonzero for a high or critical finding or an input
error. If Aider cannot find the script, confirm it is under `scripts/` in the
Git root. If it cannot find `lintlang`, check that its executable is on the
PATH from which you launch Aider.
