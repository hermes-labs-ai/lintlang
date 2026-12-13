# Gemini CLI extension

LintLang's repository root is a Gemini CLI extension. Its `AfterTool` hook runs
after successful `write_file` and `replace` calls, scans supported
language-bearing files, and appends concise repair guidance to the tool result.
It does not block or rewrite the file. Clean and unsupported files add no
context. Scanning `GEMINI.md` with the standalone CLI does not require this extension.

## Prerequisites

Use an already configured Gemini CLI with Git and [uv](https://docs.astral.sh/uv/)
on the host's `PATH`. The hook runs source bundled in the installed extension
and asks uv for exactly `PyYAML==6.0.3` in an isolated cached environment. The
first invocation may need network access to fill the dependency cache. The
scanner itself is offline.

## Install and verify

Install the released LintLang 0.10.0 source pinned to its exact commit.
With Gemini CLI 0.73.0, a clean install and a direct hook fixture were verified.
[LintLang v0.10.0 release](https://github.com/hermes-labs-ai/lintlang/releases/tag/v0.10.0)

```bash
gemini --version
gemini extensions install https://github.com/hermes-labs-ai/lintlang --ref=cdc8a88c1fb212a5384728ab0a2f5e4ca74107c9
gemini extensions list
```

Review the installation consent prompt. The extension list should show
`lintlang (0.10.0)` enabled with `Type: git` and the ref above. Restart Gemini CLI
to load the installed hook. Gemini copies the bundled scanner into its extensions
directory, so this install provides the scanner as well as the hook.

The [Gemini CLI gallery](https://geminicli.com/extensions/) copies
`gemini extensions install https://github.com/hermes-labs-ai/lintlang`. In a fresh
install with Gemini CLI 0.73.0, that command showed `Type: github-release` and
`Release tag: v0.10.0`. Check the listed tag when using the gallery command. Use
the explicit `--ref` above to select 0.10.0.

### Try a finding and repair

1. In a disposable workspace, ask Gemini to use `write_file` to create
   `skills/pdf-tools/SKILL.md` with this content. Ask it to report the finding
   before changing anything else.

   ```markdown
   ---
   name: pdf-helper
   description: Fill and merge PDF forms. Use when the user mentions a PDF.
   ---

   # PDF tools

   Merge the selected PDFs in the order requested.
   ```

2. After the write succeeds, look for `H1.9` in Gemini's response. It points to
   the mismatch between the front matter `name` and the directory `pdf-tools`.
3. Ask Gemini to use `replace` to change `name: pdf-helper` to `name: pdf-tools`.
   The corrected file produces no LintLang guidance for this edit.

### Earlier verified setup

LintLang 0.9.0 was verified with Gemini CLI 0.72.0 using Git ref
`8c624b1cc71d99b57efc92148ac8d3e05209e45c`. A local model fixture drove the
host's real write and replace calls to verify the hook.
[LintLang v0.9.0 release](https://github.com/hermes-labs-ai/lintlang/releases/tag/v0.9.0)

LintLang 0.5.3 was verified with Gemini CLI 0.32.1 using Git ref
`f89c3b0b8986fad162859dca052a8d5fe227eede`.
[LintLang v0.5.3 release](https://github.com/hermes-labs-ai/lintlang/releases/tag/v0.5.3)

## Behavior and limits

The hook handles `.yaml`, `.yml`, `.json`, `.txt`, `.md`, `.prompt`, and `.py`.
It returns at most eight findings plus an omitted count, includes stable codes,
locations, severities, descriptions, and repair suggestions, and omits the raw
`evidence` field. Hook execution is capped at 30 seconds.

Guidance is advisory. Gemini completes the edit first, and the hook leaves the
file as Gemini wrote it. A successful edit to an eligible Git-ignored file can
also produce guidance. The scanner runs locally. Source-derived diagnostics
enter Gemini's tool response and are subject to the host provider's handling of
that response.

## Local development

From a repository checkout:

```bash
gemini extensions validate .
gemini extensions install . --consent
```

Review the local source before using `--consent` to skip the confirmation
prompt. Restart the session after installation. Verify the hook against the
specific checkout you install.

## Troubleshooting and removal

Check `gemini extensions list` for the source and enabled state, confirm uv is
available in the host's environment, and restart the session after changes.
Only successful `write_file`/`replace` edits on supported files trigger the hook.
No added context can mean a clean or unsupported input; it does not establish
that all vendor-specific content was extracted. For cache/download failures,
inspect the hook error rather than assuming that an ambient pip installation
will supply the bundled runner's dependencies.

Use the host's terminal extension controls, then restart the session:

```bash
gemini extensions disable lintlang
gemini extensions uninstall lintlang
```

See the [Gemini CLI extension reference](https://geminicli.com/docs/extensions/reference/)
for host management semantics; removal does not require uninstalling other
extensions or the Gemini CLI itself.

Related: [integrations](integrations.md), [technical reference](../llms-full.txt),
[README](../README.md).
