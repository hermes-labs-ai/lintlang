# LintLang for DeepSeek Harness

Use the `lintlang` skill to audit a named `SKILL.md`, agent instruction file, or tool definition. LintLang reports rule IDs and repair guidance through a deterministic local scan. The bundle registers the skill at startup. Scanning runs on request through the normal DSH tool permissions.

The bundle ships the [LintLang 0.10.0 skill](https://github.com/hermes-labs-ai/lintlang/blob/v0.10.0/skills/lintlang/SKILL.md). Install LintLang 0.10.0 separately on the host's `PATH`, or make `uvx` available so the skill can fetch the pinned release. The scanner works offline once installed.

## Install

This bundle targets DeepSeek Harness `0.2.2-rc.5`. In the web profile, run the command below and restart DSH. For a reproducible installation, replace `main` with the complete commit SHA shown in the marketplace or source history.

```sh
dsh plugin --profile web add 'git+https://github.com/hermes-labs-ai/lintlang.git#main&path:/integrations/deepseek-harness'
```

The package needs no build or lifecycle script. The bundle adds no provider or credentials.

## Try an audit

Create `ticket-lookup/SKILL.md` in a scratch project with `name: different-name` in its frontmatter and a description such as “Look up an existing ticket by its ID when asked for its current status.” Ask DSH to use `lintlang` and audit that file. Look for `H1.9`, correct the name to `ticket-lookup`, and audit again to confirm the finding clears.

To remove the bundle, run `dsh plugin --profile web remove @hermes-labs-ai/dsh-lintlang` and restart DSH.
