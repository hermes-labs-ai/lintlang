# Check staged agent instructions with Lefthook

Use this pre-commit job to scan the Git index. The check covers staged regular
files named `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, or `SKILL.md` anywhere in
the repository. Ordinary Markdown, deleted files, and symbolic links are skipped.
The job leaves the index and working tree intact.

## Set up the hook

Install [Lefthook](https://lefthook.dev/installation/) and Python 3.10 or newer.
The example was tested with Lefthook 2.3.2 and LintLang 0.10.0 on macOS. The
checker script gives the same results with LintLang 1.0.1.
Install LintLang on the PATH used by Git and Lefthook.

```sh
uv tool install 'lintlang==1.0.1'
lintlang --version
```

Copy the [hook configuration](lefthook.yml) to the repository root and the
[checker](.lefthook/pre-commit/lintlang-index.py) to
`.lefthook/pre-commit/lintlang-index.py`. If the project already has a
`lefthook.yml`, append the `lintlang` job to its `pre-commit.jobs` list.

```sh
lefthook install
```

## Check a change

For a first check in a test repository, add `Retry until success.` to
`AGENTS.md` under an Instructions heading and stage the file.

```sh
git add AGENTS.md
lefthook run pre-commit
```

LintLang reports H2 and the gate fails. Replace the retry with a bounded policy,
stage the repair, and rerun the hook. Git also runs the check on each commit.
High and critical findings block the commit.

If the file still fails after you edit it, use `git diff --cached -- AGENTS.md`
to inspect the staged instructions. Stage the repair before retrying. If
Lefthook reports a missing runner, confirm that both `python3` and `lintlang`
are available in the environment that launched the commit.

If installation reports a custom Git hooks path, coordinate the existing hook
manager before changing it. Use `lefthook run pre-commit` to try the job without
replacing the installed hook.
