# Check the instruction file Codex actually uses

[Codex](https://learn.chatgpt.com/docs/agent-configuration/agents-md) checks each directory from the project root to its working directory. A nonempty `AGENTS.override.md` takes precedence over `AGENTS.md` in the same directory. Your project can also configure fallback filenames. Start a new Codex session after changing a file it loads.

## Scan an override with LintLang 0.10.0

The released 0.10.0 scanner requires an explicit path for `AGENTS.override.md`. It reads the override as generic Markdown, so role language can trigger chat-prompt checks and instruction-specific checks such as H4.5 require a build that recognizes the override. From your repository root, with [uv](https://docs.astral.sh/uv/) and Python 3.10+, run the following command with your actual path.

```sh
uvx --isolated lintlang@0.10.0 scan --fail-on review -- services/payments/AGENTS.override.md
```

For a custom Markdown fallback name, substitute its path in the same command. To check guidance from more than one directory, list the selected files after `--`. LintLang scans those files independently by default. [Cross-file checks](https://lintlang.ai/docs/instruction-conflicts) look for direct contradictions and leave precedence decisions to the host and your team.

Source builds with override discovery scan both `AGENTS.md` and `AGENTS.override.md` when they share a directory. The GitHub initializer can pick `AGENTS.md` first. To generate a workflow for the override, select it explicitly with `lintlang init --github --path services/payments/AGENTS.override.md` and check the generated Action's scanner version.

## Reproduce a finding and repair

In a new empty directory, create a regular file and an override in the same subdirectory.

```sh
mkdir -p services/payments
printf '%s\n' 'Use JSON for the final response.' > services/payments/AGENTS.md
printf '%s\n' 'Respond in JSON.' 'Respond in Markdown.' > services/payments/AGENTS.override.md
uvx --isolated lintlang@0.10.0 scan --fail-on review -- services/payments/AGENTS.override.md
```

Expect `REVIEW`, an `H6` finding in `AGENTS.override.md`, and exit 1. Keep one output format and run the same command again.

```sh
printf '%s\n' 'Respond in JSON.' > services/payments/AGENTS.override.md
uvx --isolated lintlang@0.10.0 scan --fail-on review -- services/payments/AGENTS.override.md
```

Expect `PASS` and exit 0. If your CI sees the tracked override, run the same pinned command after checkout and uv setup to check later changes. Omit `--fail-on review` for advisory findings. Keep local or untracked overrides in your local check.
