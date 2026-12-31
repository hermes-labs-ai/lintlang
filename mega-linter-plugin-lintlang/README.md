# LintLang for MegaLinter

This external plugin adds `AI_LINTLANG` to an existing MegaLinter installation.
By default, it selects conventionally named agent-instruction, prompt, tool,
skill, and system files for LintLang's deterministic local scan. The scanner
makes no LLM calls; loading the plugin and installing its package can use the network.

The [MegaLinter catalog warning](https://megalinter.io/beta/plugins/lintlang/#megalinter-checks)
applies to the Docker descriptor below. It lacks `native_install`, and native
mode skips Docker installation commands. For a local scan without Docker,
[run the native beta with SARIF](#run-without-docker) using the separate
`native/` descriptor and a preinstalled scanner.

On GitHub Actions, [try one advisory check on a pull request](../docs/github.md#try-one-advisory-check)
to review findings for one tracked instruction file before enabling enforcement.

## Reproduce a retry finding before changing CI

Open the [sample SKILL.md](https://lintlang.ai/playground?mode=skill#github=hermes-labs-ai/lintlang/blob/6f72b73f07ec617feb04a0e119da6309dec19951/examples/real-world/retry-bounds/fixtures/unbounded/retry-example/SKILL.md).
Choose **Load file** to fetch the public example from GitHub, then **Run scan**.
The browser checks the text without running the skill. Expect FAIL with H2 on
line 12. To show a teammate the finding, use **Copy summary** and review the
Markdown before sharing it.

Replace `Retry until success.` on line 12 with the following instruction.

> Retry at most three times. Stop after three failed attempts and return the error.

Run the scan again. Expect PASS. This checks the wording. To verify behavior,
make a test service fail on every call and count the attempts.

## Configure

The example pins a reviewed descriptor that installs LintLang 0.10.0.
Use a multi-linter Docker image. Standalone single-linter images skip plugins.
With MegaLinter’s default selection, add only the descriptor to `PLUGINS` in
`.mega-linter.yml`. Append it to any existing list, including inherited entries.

```yaml
PLUGINS:
  - https://raw.githubusercontent.com/hermes-labs-ai/lintlang/1cd8e594252bbce3ca0197acdd7ad69815928102/mega-linter-plugin-lintlang/lintlang.megalinter-descriptor.yml
```

**Keep the default checks.** Starting an `ENABLE_LINTERS` list with only
`AI_LINTLANG` can turn off every other linter. Leave an absent or empty list
alone if you use the defaults.

If a nonempty `ENABLE` or `ENABLE_LINTERS` already limits the run, add
`AI_LINTLANG` to `ENABLE_LINTERS` only if needed. Keep the enabled descriptors
and all existing linters, including those from `EXTENDS` or CI variables.
Check for explicit exclusions before changing the
[activation settings](https://megalinter.io/latest/config-activation/).

Run CI on the same inputs before and after the change. Include a matching file
such as `AGENTS.md`. Confirm that `AI_LINTLANG` checks it and that the previously
active linters still run.

For a local checkout, use the local descriptor instead of the HTTPS URL.

```yaml
PLUGINS:
  - file://mega-linter-plugin-lintlang/lintlang.megalinter-descriptor.yml
```

Avoid following `main` for this URL. Between a release merge and the
PyPI upload, a build that follows `main` can request a package that is
still unavailable. To upgrade, check the [published files](https://pypi.org/project/lintlang/#files),
review the descriptor at the matching release commit and replace the
commit ID in the URL. Check the same pin before using a local descriptor.

For the 1.0.0 release, wait for both files on PyPI before using its Docker
or native descriptor. The 1.0.0 Docker descriptor runs
`pip install --no-cache-dir lintlang==1.0.1` inside the existing image, then invokes:

```console
lintlang scan --fail-on fail <selected files>
```

FAIL makes the linter exit nonzero; REVIEW remains advisory. Input errors also
remain nonzero. Default selection covers conventional agent-language names
(`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, Copilot `*.instructions.md`, and names
containing `agent`, `prompt`, `tool`, `skill`, `system`, or `instruction`) rather
than every Markdown, YAML, JSON, or Python file.

To deliberately broaden your scope, configure the per-linter override with the
file extensions you own:

```yaml
AI_LINTLANG_FILE_EXTENSIONS:
  - .yaml
  - .yml
  - .json
```

MegaLinter passes matching files to LintLang. Use its normal
`FILTER_REGEX_EXCLUDE` or `AI_LINTLANG_FILE_NAMES_REGEX` controls for a narrower
or differently named scope. Inspect the selected file list; no findings is not
proof that the intended files were selected.

## Generate a SARIF report

In Docker, enable the SARIF reporter in the same `.mega-linter.yml` to include
LintLang findings in the combined `megalinter-reports/megalinter-report.sarif`.

```yaml
SARIF_REPORTER: true
```

If you already set `SARIF_REPORTER_LINTERS`, include `AI_LINTLANG` in that list.
The report carries LintLang rule IDs and file locations. A FAIL still returns a
nonzero exit. With the SARIF reporter off, LintLang uses its terminal format.

## Run without Docker

The tested beta setup used Python 3.13, MegaLinter
`10.2.0.post0.dev20261205101557` and LintLang `0.10.0`. The native descriptor
uses `runtime_provided`, so the scanner must already be on your path.
Use this **LintLang-only trial** in a separate checkout you have reviewed
and trust. These selection lists exclude other checks. Keep your shared CI
configuration intact.

```yaml
PLUGINS:
  - https://raw.githubusercontent.com/hermes-labs-ai/lintlang/v1.0.1/mega-linter-plugin-lintlang/native/lintlang.megalinter-descriptor.yml
ENABLE_LINTERS:
  - AI_LINTLANG
NATIVE_LINTERS:
  - AI_LINTLANG
```

From the repository root, activate a fresh Python 3.13 virtual environment and
install both packages in it.

```console
python -m pip install lintlang==1.0.1 'megalinter == 10.2.0.post0.dev20261205101557'
lintlang --version
megalinter run --trust-repo-commands --runtimes never --json --sarif
```

Use `--trust-repo-commands` only in a checkout whose config, commands, and plugin
sources you trust. A fresh native setup requires this option to load
repository-declared plugins. The option also enables commands and remote
extensions declared by the repository.
Keep using the Docker descriptor in Docker workflows.

In `megalinter-reports/mega-linter-report.json`, find the `AI_LINTLANG` entry
under `linters` and confirm its `files` list includes your intended files. Open
the combined `megalinter-reports/megalinter-report.sarif` or LintLang's own
`megalinter-reports/sarif/AI_LINTLANG.sarif` to see rule IDs and file locations.
In the fixture trial, `agent-bad.yaml` produced an H2 finding and the run
exited 1. The clean fixture exited 0 with an empty LintLang result list.

See the [LintLang MegaLinter guide](https://lintlang.ai/integrations/megalinter#native-mode-beta)
and [MegaLinter native mode documentation](https://megalinter.io/beta/install-native/).

## Verify in-process

From the LintLang repository root:

```console
python -m pytest -q tests/test_megalinter_plugin.py
```

These tests validate the descriptor contract and prove that its arguments pass
`samples/clean_config.yaml` while failing `samples/bad_tool_descriptions.yaml`.
They exercise the CLI in-process, not MegaLinter's loader.

## Verify against a real container

To verify the loader, runtime installation, and exit behavior, use a scratch
workspace containing `.mega-linter.yml`, this plugin directory, and two fixtures
copied from `samples/`: `agent-clean.yaml` from `clean_config.yaml`, and
`agent-bad.yaml` from `bad_tool_descriptions.yaml`. The renamed files match the
plugin's default selector. This scratch configuration runs only LintLang.

```yaml
# .mega-linter.yml
PLUGINS:
  - file://mega-linter-plugin-lintlang/lintlang.megalinter-descriptor.yml
ENABLE_LINTERS:
  - AI_LINTLANG
VALIDATE_ALL_CODEBASE: true
LOG_LEVEL: INFO
```

```console
docker run --rm --platform linux/amd64 \
  -v "$PWD:/tmp/lint:rw" -e DEFAULT_WORKSPACE=/tmp/lint \
  oxsecurity/megalinter:v8
```

Confirm selection and the expected FAIL with the bad fixture present. Remove
that fixture and rerun to check the clean outcome. The `v8` image tag is mutable;
record the actual image version and scanner version for your trial.

The recorded MegaLinter 8.8.0 trial installed LintLang 0.5.3 and exercised the
current selector in a workspace containing `AGENTS.md`, `bad-agent.yaml`, and
unrelated metadata. It initialized `AI_LINTLANG` and selected only the two
conventionally named instruction surfaces. The bad fixture produced FAIL; after
removing it, only `AGENTS.md` was selected and the process exited 0. This is
historical loader/selector evidence, not a new real-container test of the current
1.0.1 package, nor a claim about agent behavior or adoption.

The descriptor also validates against MegaLinter's published
[descriptor JSON schema](https://github.com/oxsecurity/megalinter/blob/main/megalinter/descriptors/schemas/megalinter-descriptor.jsonschema.json).

## Troubleshooting and removal

For an absent linter, inspect descriptor loading and `ENABLE_LINTERS`. For absent
files, inspect the selector and overrides before broadening scope. For installation
errors, check the container's package-download access; a scanner's offline
analysis does not make runtime package installation offline.

Remove only the LintLang descriptor entry and `AI_LINTLANG`-specific configuration
to disable this integration. Preserve unrelated plugins and linters.

Related: [integrations](../docs/integrations.md), [GitHub CI](../docs/github.md),
[technical reference](../llms-full.txt), [README](../README.md).
