# Check Droid instruction edits with LintLang

Run a local check after Droid creates or edits `AGENTS.md` or a project skill's `SKILL.md`.
The hook shows a warning in Droid when LintLang finds a problem. It leaves the edit in place
so you can review and fix the finding before committing.

## First scan

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.10 or newer.
From the LintLang checkout, replay a missing skill description and its repair:

```sh
uv tool install lintlang==1.0.1
lintlang scan --fail-on fail -- examples/real-world/skill-empty-description/fixtures/broken/release-notes-drafter/SKILL.md
lintlang scan --fail-on fail -- examples/real-world/skill-empty-description/fixtures/fixed/release-notes-drafter/SKILL.md
```

The first scan reports `H1.1` and exits `1`. The repaired file passes and exits `0`.
In your own repository, run `lintlang scan --show-all -- AGENTS.md` or pass the path to one of your skills.

## Check future edits in Droid

1. Copy [the hook script](hooks/lintlang_post_tool.py) to `.factory/hooks/lintlang_post_tool.py`
   in the target repository. Add [the example matcher group](hooks.json) to the effective project
   `PostToolUse` array. Extend the file that already defines the event, whether it is
   `.factory/hooks.json`, legacy `.factory/hooks/hooks.json`, or the `hooks` object in
   `.factory/settings.json`. For a project without hooks, copy the example to `.factory/hooks.json`.
2. Start Droid from the target repository root on macOS or Linux and check `/hooks` → **Effective**.
   Expect the LintLang `PostToolUse` group for `Create|Edit`. The replay below was verified with
   Droid 1.33.0 on macOS.
3. In a disposable worktree, ask Droid to use its `Create` tool to make
   `.factory/skills/release-notes-drafter/SKILL.md` using the broken example from the first scan.
   Droid shows a `LintLang reported FAIL` warning with `H1.1`. Use the `Edit` tool to add the
   fixed description. A clean scan completes quietly.

The hook reads only the named file after successful `Create` and `Edit` events. It checks
`AGENTS.md` and `SKILL.md` under the repository root's `.factory/skills/`, `.agents/skills/`,
and `.agent/skills/` directories.
The warning contains the verdict and rule IDs. The hook sends no file contents to an API or
to Droid's model. Run a terminal scan for details, after a human edit, or after changes made
with shell commands or `ApplyPatch`.

If the warning says LintLang could not run, check `lintlang --version` from the shell that
launches Droid and make the installed executable available on that shell's `PATH`. If you
see no hook, check enabled project hooks in `/hooks` and verify Droid is running from the
repository root. To disable the integration, remove its matcher group from the file you edited.
Project hooks execute local code with Droid's environment. In headless runs, use
`--require-folder-trust` to withhold hooks from untrusted folders. See
[Factory's hook reference](https://docs.factory.com/harness/hooks) for scope and trust settings.
