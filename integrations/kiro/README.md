# LintLang on Kiro instruction edits

Run a local static scan when Kiro creates or edits a Markdown file under `.kiro/steering/` or a skill at `.kiro/skills/<name>/SKILL.md`. The workspace hook sends Kiro the verdict, finding IDs, severities and line numbers. It leaves the completed edit in place. The hook uses an installed scanner and sends no file contents, excerpts or suggestions to the agent.

## Try a Kiro skill before installing the hook

Use Python 3.10+ and [uv](https://docs.astral.sh/uv/getting-started/installation/). In a test project, save this as `.kiro/skills/release-notes-drafter/SKILL.md`.

```markdown
---
name: release-notes-drafter
description:
---
# Release notes drafter

Draft release notes from merged pull requests.
```

```bash
uvx --from lintlang==0.10.0 lintlang scan --fail-on fail -- .kiro/skills/release-notes-drafter/SKILL.md
```

Expect `FAIL`, `H1.1` at line 3, and exit 1. Replace line 3 with `description: Draft release notes from merged pull requests when preparing a release.` and run the same command. Expect `PASS` and exit 0.

## Run after Kiro edits

Use Kiro CLI V3 or the current Kiro IDE on macOS or Linux. Install LintLang on the same machine as Kiro, and make `python3` and `lintlang` available on the PATH Kiro inherits.

```bash
uv tool install lintlang==0.10.0
lintlang --version
```

Copy the two files from this directory into your project root at these paths:

| Source file | Workspace destination |
| --- | --- |
| [lintlang.json](lintlang.json) | `.kiro/hooks/lintlang.json` |
| [lintlang-hook.py](lintlang-hook.py) | `.kiro/scripts/lintlang-hook.py` |

Inspect both files before trusting the workspace. Open it in Kiro or start `kiro-cli chat --v3` from its root, then check both entries in **Agent Hooks** or `/hooks`. Ask Kiro to create the example skill above with the empty description. Its hook result reports `LintLang FAIL. 1 finding. H1.1 (high at line 3).` Ask Kiro to edit line 3 to the complete description. The next result reports `LintLang PASS. 0 findings.`

Kiro's [file triggers](https://kiro.dev/docs/hooks/types/#file-create) fire for agent-driven changes. For an edit you make in the editor or shell, run `lintlang scan -- <file>` directly. Use `lintlang scan --discover .` for a broader repository check, or add `--fail-on review` when you want the CLI to act as a gate.

If the two hooks are missing, start a new trusted workspace session and verify you are on the V3 harness and that the JSON is under `.kiro/hooks/`. If Kiro cannot find the scanner, use `uv tool update-shell` and restart Kiro from the configured shell. To stop automatic checks, set `enabled` to `false` on both entries or remove `.kiro/hooks/lintlang.json` from your project.
