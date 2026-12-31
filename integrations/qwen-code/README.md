# Review instruction edits in Qwen Code

Add LintLang to a Qwen Code project to flag problems after an instruction edit.
The extension checks the saved file and adds rule IDs, severities, and line
numbers to the tool result. You can inspect the full report in a terminal.

## Install and try a scan

Use Qwen Code 0.30.0 on macOS or Linux with Python 3.10 or later. Review the
extension in this directory and install the scanner on the PATH that launches
Qwen Code.

```sh
pipx install lintlang==1.0.1
lintlang --version
```

From the root of your Qwen Code project, use the absolute path to this directory
in your LintLang checkout:

```sh
qwen extensions install /path/to/lintlang/integrations/qwen-code --scope project --local-only
qwen extensions list
```

Review the installation prompt, then start a new Qwen Code session in the
project. The extension list should show `lintlang-instructions` enabled for the
workspace. To use it in another project, install it from that project's root.

In a scratch project, ask Qwen Code to create
`.qwen/skills/release-notes-drafter/SKILL.md` with its `write_file` tool:

```markdown
---
name: release-notes-drafter
description: ""
---

# Release notes drafter

Summarize the merged changes for the requested release.
```

The tool result should show `HIGH H1.1`. You can reproduce the finding from
your project terminal with:

```sh
lintlang scan .qwen/skills/release-notes-drafter/SKILL.md --fail-on fail --show-all
```

Ask Qwen Code to use its `edit` tool to replace the empty description with
`Draft release notes from merged changes when a release is ready.` The advisory
clears on the new tool result. Expand the tool result for details, or run the
terminal command again to see the fixed file pass.

## What the hook checks

The hook runs after each successful `write_file` or `edit` on a supported file
inside the current project. It checks `QWEN.md`, `AGENTS.md`, `SKILL.md`,
`.qwen/QWEN.local.md`, and Markdown under `.qwen/rules/` or `.qwen/agents/`.
It reads up to 256 KiB from regular files and skips symlinks. The outer timeout
is eight seconds in
[Qwen Code 0.30.0](https://github.com/QwenLM/qwen-code/blob/v0.30.0/packages/core/src/hooks/hook-timeout.ts).
Run the CLI directly after edits made through a shell command or another editor:

```sh
lintlang scan QWEN.md --show-all
```

The extension sends the file to the local scanner and supplies Qwen Code a
short advisory containing only the finding count, rule IDs, severities, and line
numbers. The advisory can appear in the session transcript and model context.
Edits stay in place and the session continues.

If a finding is missing, check that `lintlang --version` returns 1.0.1 in the
environment that starts Qwen Code, then check `qwen extensions list` from the
project root. Run the same scan directly to check what LintLang inspected.

To refresh this project-local copy after pulling a newer checkout, repeat the
install from the project root:

```sh
qwen extensions install /path/to/lintlang/integrations/qwen-code --scope project --local-only
qwen extensions list
```

Qwen Code 0.30.0's `extensions update` leaves workspace-scoped copies in place.
When the hook files change, the reinstall selects a different `[slot: …]`
in the list even if the version number is unchanged. Verify the extension is
enabled for the workspace and start a new Qwen Code session. To remove it,
run `qwen extensions uninstall lintlang-instructions`.

[Qwen Code extensions](https://qwenlm.github.io/qwen-code-docs/en/users/extension/introduction/)
and [Qwen Code hooks](https://qwenlm.github.io/qwen-code-docs/en/users/features/hooks/)
describe extension scope and tool-result behavior.
