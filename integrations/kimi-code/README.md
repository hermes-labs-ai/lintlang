# LintLang for Kimi Code CLI

Review an edited `AGENTS.md` or `SKILL.md` as soon as Kimi finishes writing it. The plugin adds a short LintLang advisory to the successful `Write` or `Edit` result when there are structural findings or the scan cannot run.

## Install

Use Kimi Code CLI 2.10.0 or newer on macOS or Linux. Install the CLI into the same environment that launches Kimi, then clone LintLang somewhere outside the project you want to review.

```sh
uv tool install 'lintlang==1.0.1'
lintlang --version
python3 --version
mkdir -p "$HOME/src"
git clone https://github.com/hermes-labs-ai/lintlang.git "$HOME/src/lintlang"
```

If the terminal cannot find `lintlang`, run `uv tool update-shell` and open a new shell. The hook requires Python 3.10 or newer on `PATH`.

Start `kimi` in a local project. In the Kimi input box, run `/plugins install <absolute-path-to-clone>/integrations/kimi-code` using the actual local path. Approve the plugin after reviewing its manifest and hook, then use `/reload` or start a new session. Run `/plugins info lintlang` to see the installed plugin. Kimi makes a managed copy and enables it for your user profile. [Kimi Code plugin management](https://moonshotai.github.io/kimi-code/en/customization/plugins)

## First and recurring use

In a disposable project, ask Kimi to create `.kimi-code/skills/release-notes-drafter/SKILL.md` with `Write`, using this content.

```markdown
---
name: release-notes-drafter
description:
---

Read release notes before drafting.
```

The tool result includes `LintLang: FAIL` and `H1.1 at line 3`. To see the full finding directly, run the local CLI from that project.

```sh
lintlang scan .kimi-code/skills/release-notes-drafter/SKILL.md --fail-on fail --show-all
```

Ask Kimi to use `Edit` to set `description: Draft release notes from merged changes when a release needs a changelog.` The next tool result reports the successful edit without the advisory. The terminal scan now reports `PASS`.

Keep the plugin enabled to review future edits to those instruction filenames. For changes made by an editor or a shell command, run `lintlang scan --discover .` from the project root. The hook reads the edited file locally, up to 512 KiB, and returns finding counts, codes and line numbers in Kimi's tool result. It extracts those fields from the local report and discards the report text. Kimi can include the advisory and original tool result in its ordinary model context. The hook runs the installed executable, performs no automatic downloads or rewrites, and never blocks the edit.

## Troubleshooting

- **Missing CLI**. Start Kimi from a shell where `lintlang --version` works. Managed or newly opened app sessions can have a different `PATH`.
- **No advisory**. Start a local session, confirm `/plugins info lintlang` shows the plugin enabled, and use `Write` or `Edit` on an in-workspace instruction file. Clean files and unrelated writes produce their ordinary tool output. The hook skips paths with symlink components. Open the same project by its real filesystem path if you launched Kimi through a symlink.
- **Remote environment**. Before binding a Kimi session to a remote environment, run `/plugins disable lintlang` and then `/reload`. Kimi runs plugin hooks on the local machine and provides local paths even when an edit took place remotely. Run the terminal scan on the remote host. Re-enable the plugin and reload when you return to local work. [Kimi Code hooks](https://moonshotai.github.io/kimi-code/en/customization/hooks)
- **Update or remove**. Review and pull changes into the source clone, reinstall from the same path to update the managed copy, and open a new session. Disable with `/plugins disable lintlang` or remove with `/plugins remove lintlang`, then use `/reload` or start a new session.
