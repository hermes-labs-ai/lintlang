# LintLang for Hermes Agent

LintLang adds a bounded `pre_verify` check for changed agent instructions and configuration. It requires Hermes Agent 0.23.6 or later.

## Install

Use Hermes Agent's [plugin installation guide](https://github.com/NousResearch/hermes-agent/blob/main/website/docs/user-guide/features/plugins.md) to install the plugin from this repository:

```bash
hermes plugins install hermes-labs-ai/lintlang/integrations/hermes-agent --enable
hermes plugins list
```

The plugin manifest pins LintLang 0.9.0 from PyPI. The plugin manager installs it into Hermes Agent's environment.

## Checks and local access

At the first verification attempt of a coding turn, the hook receives changed paths from Hermes Agent. It scans existing regular files whose names or locations indicate agent instructions, prompts, skills, tools, or agent configuration. Examples include `AGENTS.md`, `CLAUDE.md`, `SKILL.md`, agent or prompt directories, and JSON or YAML tool schemas. It scans those changed files and no repository-wide file set.

The hook uses the changed paths supplied by Hermes Agent. The adapter does not invoke Git to enumerate files. The underlying LintLang scanner may use read-only `git -C <repo> ls-files -z` during H4 relative-reference checks in a Git checkout to resolve tracked path names. It reads selected file contents locally and does not read every tracked file's contents for that check.

## Continuation behavior

`PASS` and `REVIEW` do not interrupt the turn. An eligible `FAIL` or `ERROR` requests one continuation with a reproduction command. Its message can include paths and diagnostics for up to five files, then a summary of additional inputs. Diagnostics can include text copied from a scanned file. Hermes Agent may pass the continuation into the configured model's context. Later verification attempts do not trigger another continuation.

The hook and scan make no model or network calls. They request no credentials, send no telemetry, and start no background jobs. Installing the plugin downloads its source and the pinned LintLang package from GitHub and PyPI.

For a reported issue, run `lintlang scan <path> --fail-on fail` on the named file and review the findings. A clean scan reports the result of the static checks that ran.
