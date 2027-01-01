# LintLang for DeepSeek Harness

Use the `lintlang` skill to audit a named `SKILL.md`, agent instruction file, or tool definition. LintLang reports rule IDs and repair guidance through a deterministic local scan. The bundle registers the skill at startup. Scanning runs on request through the normal DSH tool permissions.

Install the scanner version specified in the [bundled LintLang skill](skills/lintlang/SKILL.md) on the host's `PATH`, or make `uvx` available to fetch that release. The scanner works offline once installed.

## Install

Check your version with `dsh --version`. Bundle `0.1.4` supports DeepSeek Harness `0.2.2-rc.5`, `0.3.0-rc.2`, `0.3.0-rc.3`, `0.3.0-rc.4` and `0.4.0-rc.2`. If DSH rejects an older bundle on one of these versions, install the updated bundle below. Keep the host version check enabled.

Use the full quoted URL, including the subdirectory. The repository root contains the Pi package. For a reproducible installation, replace `main` with the complete commit SHA shown in the marketplace or source history.

```sh
dsh plugin --profile web add 'git+https://github.com/hermes-labs-ai/lintlang.git#main&path:/integrations/deepseek-harness'
dsh plugin --profile web list
```

Look for `@hermes-labs-ai/dsh-lintlang` in the list, then restart DSH. The bundle needs no build or lifecycle script and adds no provider or credentials.

### If DSH reports `declares no dsh.bundle`

A command ending in `github:hermes-labs-ai/lintlang` can exit successfully while installing only `@hermes-labs/lintlang-pi`. If you added that dependency by mistake, remove it from the web profile with the command below. Then repeat the [install steps](#install) with the full URL.

```sh
dsh plugin --profile web remove @hermes-labs/lintlang-pi
```

## Try an audit

Create `ticket-lookup/SKILL.md` in a scratch project with `name: different-name` in its frontmatter and a description such as “Look up an existing ticket by its ID when asked for its current status.” Ask DSH to use `lintlang` and audit that file. Look for `H1.9`, correct the name to `ticket-lookup`, and audit again to confirm the finding clears.

To remove the bundle, run `dsh plugin --profile web remove @hermes-labs-ai/dsh-lintlang` and restart DSH.
