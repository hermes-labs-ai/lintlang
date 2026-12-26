# Integrations and ecosystem

Choose where to run the same static checks: local review, a commit/CI gate, or
bounded feedback inside an agent host. Scanning `AGENTS.md`, `CLAUDE.md`,
`GEMINI.md`, or Copilot instructions with the CLI does not install a native
plugin, validate every host-specific setting, or establish provider compatibility.

## Choose a workflow

| Integration/workflow | Trigger | Prerequisite | Advisory or blocking | Setup and limits |
| --- | --- | --- | --- | --- |
| skills.sh | Compare instructions or audit a file on request | Node.js 22.20+, npm and a LintLang runner | Advisory by default | [Choose a LintLang skill](#choose-a-lintlang-skill) |
| Skill authoring | Before running skill evals | A structural validator and an authored `SKILL.md` | Advisory instruction findings | [Skill authoring](#skill-authoring) |
| npm skills | After updating an npm dependency and running `skills sync` | macOS or Linux, Node.js 22.20+, npm, and uv | Stale copies or links fail before scanning. Findings are advisory by default. | [Check a synced npm skill](../examples/npm-synced-skills/README.md) |
| Rulesync | Before generating host skills or when shared skills change | Rulesync and a LintLang runner | Advisory by default; opt-in finding threshold | [Shared skill check](../examples/rulesync/README.md) |
| TAKT with Rulesync | After the work phase of a named step | Rulesync, TAKT, an installed scanner, and project approval for the custom check | A required machine check can stop the workflow. | [TAKT machine check](../examples/rulesync-takt/README.md) |
| abt doctor | Project diagnostics on Markdown agents | Separate plugin with abt-core 0.0.1 and LintLang 0.10.0 | Project-wide H4 and H5 information | [Compare before and after](../examples/abt-doctor/README.md) |
| Dify Workflow and Chatflow | DSL export after prompt edits | Workflow or Chatflow YAML with an LLM system or completion prompt | Advisory by default, optional `--fail-on` gate | [Dify guide](../integrations/dify/README.md) |
| Microsoft Agent Framework | Before loading an authored skill or after changing its description | .NET 10 SDK, Agent Framework 1.29.0, and uv | The probe fails when the advertised description differs from the expected text. | [.NET skill loading check](../examples/dotnet-skill-loading/README.md) |
| GitHub Actions | Pull request or configured CI event | Actions enabled; committed input path | Advisory by default; opt-in finding threshold | [Advisory GitHub check](github.md#try-one-advisory-check) |
| Forgejo Actions | Push or pull request | Actions enabled, Python 3.10+ on the job runner | The example blocks high and critical findings. | [Forgejo workflow](../examples/forgejo/README.md) |
| GitHub Code Scanning | SARIF upload after a scan | Eligible repository, feature enabled, upload permissions | Scan gate and upload outcome are separate | [Code scanning](github.md#code-scanning) |
| reviewdog | Pull request scan with GitHub Actions | LintLang SARIF and a pinned reviewdog binary | The job annotates up to nine findings. | [reviewdog setup](github.md#show-lintlang-findings-in-reviewdog) |
| Super-Linter | Existing Super-Linter job | Its built-in pre-commit runner and the pinned LintLang hook | The example blocks high and critical findings. | [Super-Linter setup](../examples/super-linter/README.md) |
| GitLab Code Quality | Merge request and default-branch CI job from a versioned component or copied job | GitLab CI/CD; committed input path | Optional `--fail-on` gate | [GitLab guide](gitlab.md) |
| Buildkite | Dedicated plugin step | Linux or macOS agent with Bash and Python 3.10+ | Optional severity gate | [Buildkite plugin](https://lintlang.ai/integrations/buildkite) |
| Dagger | Pipeline or CLI call | Dagger CLI, engine and container backend | `scan` reports findings and `gate` applies a threshold. | [Stable module](https://lintlang.ai/integrations/dagger) |
| Woodpecker CI | Push or pull request | Docker backend on Linux amd64 or arm64 | Blocks review findings and scan errors | [Pinned step and local preview](../integrations/woodpecker/README.md) |
| Tekton | TaskRun for one file | Tekton v1 and a read-only source workspace | Blocks review findings and reports input errors separately | [Tekton Task](../examples/tekton/README.md) |
| Qlty | Explicit check on matching paths | Qlty and a local checkout of the Hermes plugin catalog | Reports SARIF findings and scan errors | [Opt-in source](https://github.com/hermes-labs-ai/plugins/blob/991be82743d33feeb1a13b378dc5da1a8787a9cb/README.md#qlty) |
| Jenkins | Build from source control or a multibranch job | Warnings Next Generation, a POSIX build agent, and uv | The example blocks medium-or-higher findings and keeps the build report. | [Jenkins pipeline](../examples/jenkins/README.md) |
| MCP Inspector and Agentest | Before changing tool descriptions and after recording a call | Saved tool list, OTLP trace, uv and jq | Optional description and declaration checks | [Replay a tool choice](../examples/mcp-inspector/README.md) · [Scan a paginated tool list](../examples/mcp-inspector/README.md#when-tools-arrive-on-separate-pages) |
| Promptfoo | Before validating and evaluating a suite | A local JSON chat file used by Promptfoo | Optional `--fail-on` gate before provider calls | [Promptfoo example](../examples/promptfoo/README.md) |
| Langfuse Prompt Management | Before promoting a version, or on a synced prompt commit | Bulk export or Git-synced prompt JSON and LintLang 0.10.0 | Advisory by default with an optional finding threshold | [Langfuse prompt review](../examples/langfuse/README.md) |
| pre-commit | Commit hook or explicit run | pre-commit and a configured input path | Advisory by default; opt-in severity gate | [pre-commit setup](#pre-commit) |
| pre-commit with unchanged instructions | Full Git index on every commit | Git, Python 3.10+ and pre-commit | Blocks review findings and input errors | [Managed index hook](#review-the-complete-git-index) |
| lint-staged | Commit hook or explicit staged-file check | An existing lint-staged setup and LintLang on its PATH | The sample blocks findings at medium or higher. | [lint-staged recipe](../examples/lint-staged/README.md) |
| Lefthook | Pre-commit or explicit hook run | Lefthook, Python 3.10+, and LintLang on PATH | The job checks the indexed content and blocks high and critical findings. | [Lefthook recipe](../examples/lefthook/README.md) |
| Trunk Check | Changed-file check or full scan | Trunk and the starter configuration | Use `--all` when enforcing the severity threshold across the selected files. | [Trunk starter](../examples/trunk/README.md) |
| Dev Containers | Explicit scan inside the container | Debian or Ubuntu dev container and the published LintLang Feature | Advisory by default; opt-in severity gate | [Dev Container setup](#dev-containers) · [DevPod workspace](../integrations/devcontainer/examples/devpod/README.md) |
| Eclipse Enclave | Explicit scan inside a sandbox | Enclave and the opt-in LintLang feature | Optional severity gate | [Enclave setup](../integrations/enclave/lintlang/README.md) |
| Nix | Explicit scan or recurring use from a project shell | Nix with flakes enabled | Advisory by default with an optional `--fail-on` gate | [Nix example](../examples/nix/README.md) |
| Arch Linux package | Install from source and scan after editing instructions | Arch Linux with `base-devel` and a compatible system PyYAML | Optional `--fail-on` gate | [Arch source package](../examples/arch/README.md) |
| Vim and Neovim with ALE | Editor lint event or `:ALELint` | ALE and LintLang 0.9.0+ | Advisory findings from the current instruction buffer | [Native ALE setup and fallback for older versions](../examples/ale/README.md) |
| Neovim with EFM | Open, edit, or save a `SKILL.md` buffer | Neovim 0.11+, EFM, `jq`, and LintLang 0.10.0 | Advisory diagnostics from the current skill buffer | [EFM setup](../examples/efm-langserver/README.md) |
| Sublime Text with SublimeLinter | Editor edit, load, save, or on-demand lint | SublimeLinter, the local adapter, and LintLang 0.10.0 | Advisory diagnostics from the current instruction buffer | [SublimeLinter adapter](../examples/sublimelinter/README.md) |
| Zed | Run a project task for a saved file or the active worktree | Zed 1.32.0, local project tasks, and LintLang 0.10.0 | Advisory findings in the task terminal | [Zed tasks](../examples/zed/README.md) |
| Aider | After editing a named instruction file or on demand with `/lint` | Separate Aider and LintLang installs in a project with a POSIX shell | Advisory feedback in Aider. A direct LintLang scan can block CI. | [Aider project configuration](../examples/aider/README.md) |
| Claude Code project rules | Scan a named rule or check staged rule files | Project rules under `.claude/rules/` and LintLang 0.10.0 | Advisory by default with an optional finding threshold | [Claude Code project rules](#claude-code-project-rules) |
| Claude Code | Supported `Write`/`Edit`; named-file audit on request | Claude Code plugin support; scanner runner | Non-blocking guidance; no file rewriting | [Claude Code guide](../integrations/claude-code/README.md) |
| Factory Droid | After a successful edit to an eligible instruction file | Trusted project hook and LintLang 0.10.0 | Advisory guidance in the Droid session | [Factory Droid hook](../integrations/factory-droid/README.md) |
| Kimi Code CLI | After a successful `Write` or `Edit` to an eligible instruction file | Trusted plugin, local Kimi Code CLI 2.10.0 and LintLang 0.10.0 | Advisory in the tool result | [Kimi Code setup](../integrations/kimi-code/README.md) |
| Kiro | After agent-driven file creation or save | Local workspace, Kiro CLI V3 or Kiro IDE, and LintLang 0.10.0 | Findings in the workspace hook result | [Kiro hooks](../integrations/kiro/README.md) |
| Orca | Worktree setup or explicit scan in its terminal | Trusted Orca repository setup and uv | Advisory findings in the setup terminal | [Orca worktree setup](../integrations/orca/README.md) |
| T3 Code | On demand or after a worktree thread settles | T3 Code project action and uv | The action returns nonzero on a medium-or-higher finding. | [T3 Code project action](../integrations/t3-code/README.md) |
| Cursor | Named-file audit on request | Cursor marketplace plugin support; scanner runner | Advisory verdict; no file rewriting | [Cursor setup](../integrations/claude-code/README.md#use-in-cursor) |
| GitHub Copilot CLI | Named-file audit on request | Copilot CLI plugin support; scanner runner | Advisory verdict; no file rewriting | [Copilot CLI guide](../integrations/copilot-cli/README.md) |
| GitHub Copilot project agents | Review a profile or check staged profiles | Agent profiles under `.github/agents/` | Advisory by default with an optional finding threshold | [Copilot project agents](#github-copilot-project-agents) |
| Pi | Named-file scan on request | Personal or trusted project Git package and a scanner runner | The scan reports an advisory verdict. Make corrections manually. | [Pi setup](#pi) |
| Gemini CLI | Successful `write_file` or `replace` | Configured Gemini CLI and uv. Verified with Gemini CLI 0.72.0 and LintLang 0.9.0 | Advisory correction guidance after the edit | [Install and verify](gemini-cli-extension.md#install-and-verify) |
| OpenCode | V2 direct `write` creating a file or direct `edit` changing one | Version-specific project plugin and scanner on PATH | The plugin adds non-blocking guidance. OpenCode applies the change. | [OpenCode guide](../integrations/opencode/README.md) |
| DAMAR workspace | Named-file audit or conflict check on request | Compact workspace skill and LintLang 0.10.0 | Advisory by default | [Compare instructions](../integrations/damar/README.md) |
| DeepSeek Harness | Named-file audit on request | DSH 0.2.2-rc.5, 0.3.0-rc.2, 0.3.0-rc.3 or 0.3.0-rc.4, plus LintLang 0.10.0 or `uvx` | Advisory structural verdict | [DeepSeek Harness bundle](../integrations/deepseek-harness/README.md) |
| OpenClaw | Named-file scan on request | Active OpenClaw workspace and a scanner runner | Advisory verdict | [OpenClaw setup](#openclaw) |
| Qwen Code | After a successful write or edit to an eligible instruction file | Trusted project extension, local Qwen Code 0.30.0 and LintLang 0.10.0 | Advisory in the current session | [Qwen Code extension](../integrations/qwen-code/README.md) |
| QwenPaw | Named-file scan on request | QwenPaw Skill Pool, ClawHub skill 1.0.4, and LintLang 0.10.0 or `uvx` | Advisory structural verdict | [QwenPaw setup](#qwenpaw) |
| Goose | Run a recipe against a bundled synthetic catalog | Goose CLI, a configured model provider, and LintLang | Advisory structural verdict through a read-only MCP tool | [Goose recipe](../integrations/goose/README.md) |
| Herdr | Open an audit popup in a Git checkout | Herdr 0.9.5 and a [compatible scanner](../integrations/herdr/README.md) on the server's PATH | Advisory findings for root `AGENTS.md` | [Herdr plugin](../integrations/herdr/README.md) |
| Hermes Agent | First coding-turn `pre_verify` attempt | Hermes Agent 0.23.6 or a compatible later host | One continuation for eligible FAIL/ERROR inputs | [Hermes Agent setup](#hermes-agent) |
| MegaLinter | Existing MegaLinter run | External descriptor and `AI_LINTLANG` enabled | FAIL blocks; REVIEW is advisory | [MegaLinter guide](../mega-linter-plugin-lintlang/README.md) |

The CLI itself reports findings without blocking unless a threshold is requested;
input errors remain nonzero. Host hooks are not a substitute for a CI gate.
The scanner makes no model or network calls during a scan, but installation can
download dependencies and host applications retain their own provider/network
behavior. Diagnostics returned to a host are not a promise that source-derived
text never leaves that host.

## Choose a LintLang skill

Two files can pass separately and still give opposite instructions. A single
file can leave a tool without a description. Choose the check you need, run
its command in your project, then start a fresh Codex session.

**Compare instructions with `lintlang`**

```sh
DISABLE_TELEMETRY=1 npx skills@1.12.2 add hermes-labs-ai/lintlang --skill lintlang --agent codex
```

Ask “Use $lintlang to check AGENTS.md and CLAUDE.md for conflicts.”
Look for `O1` and both line numbers when “Always run tests” clashes with
“Never run tests.” The check can miss paraphrases.
[Try the two example files](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/guide.md#check-the-files-your-agent-reads).

**Check a named file with `lintlang-audit`**

```sh
DISABLE_TELEMETRY=1 npx skills@1.12.2 add hermes-labs-ai/lintlang --skill lintlang-audit --agent codex
```

Ask “Use $lintlang-audit to check tools.yaml.” Replace `tools.yaml` with
your filename. An empty tool description triggers `H1.1` and a `FAIL` verdict.
[Try a sample and fix the description](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/compatibility.md#replay-the-tool-description-sample).

Both commands install project skills with the skills CLI's telemetry disabled.
For the scans, use Python 3.10+ with LintLang 0.10.0 on your PATH or `uvx` to
fetch it. Scans run locally. Your agent's own data settings still apply.

## Skill authoring

Validate the skill folder first, then optionally scan its instructions. In a
Python environment for authoring tools, install the versions used here:

```bash
python -m pip install "skills-ref==0.1.1" "lintlang==0.10.0"
skill_dir=path/to/your-skill
agentskills validate "$skill_dir" && lintlang scan "$skill_dir/SKILL.md"
```

The released `skills-ref` 0.1.1 package provides the `agentskills` command.
It checks the skill's metadata and folder name. A failed validation stops
the sequence. Pick the validator you already use if one is in place.

In a word-count skill, `Retry until success.` passed structural validation
and produced LintLang's H2 finding. Replacing that line with `Retry at most
three times. Stop after three failed attempts and return the error.` passed
structural validation and cleared H2. The scan is local and advisory by
default, so read the findings even when its exit status is zero.

Use [behavioral evals](https://agentskills.io/skill-creation/evaluating-skills)
to check what the agent actually does after all attempts fail.

If you use NVIDIA SkillEvaluator, [run its quality check with an optional
LintLang advisory](../examples/skillevaluator/README.md). The example shows an
output-format conflict that leaves the native quality score unchanged.

Before distributing a ZIP or `.skill` file, use the
[skill package check](../examples/skill-package-audit/README.md) to verify that
the archive contains the reviewed `SKILL.md` and scan those bytes.

When a packager changes the folder name, [compare three scans of the same
bytes](../examples/skill-location/README.md). Only the copy in the mismatched
folder triggers H1.9. The optional Knolo replay checks which result a saved
receipt retrieves.

## GitHub CI and Code Scanning

From the repository root, generate a pinned workflow for a known path:

```bash
lintlang init --github --path AGENTS.md
```

Use the [GitHub guide](github.md) for path detection, overwrite protection,
thresholds, SARIF, permissions, and fork restrictions. The maintained complete
workflow lives in [the canonical example](../examples/github-code-scanning.yml).
For an existing backlog, review [baseline adoption](baselines.md) before enabling
a stricter gate.

## Integration source repositories

The [main LintLang repository](https://github.com/hermes-labs-ai/lintlang)
contains the CLI, the GitHub Action and the integrations in this checkout.
The following CI integrations have separate release histories.

| Source | What it provides |
| --- | --- |
| [Dagger modules](https://github.com/hermes-labs-ai/lintlang-dagger) | The beta root module and stable Python module expose `scan` and `gate` in a container. |
| [Buildkite plugin](https://github.com/hermes-labs-ai/lintlang-buildkite-plugin) | A dedicated pipeline step installs the scanner and returns its exit status. |
| [GitLab component](https://github.com/hermes-labs-ai/lintlang-gitlab-component) | The source and tests for the Code Quality component published from [lintlang-ci on GitLab](https://gitlab.com/rbosch1/lintlang-ci). See the [GitLab guide](gitlab.md) for scanner pins. |

## pre-commit

Already using a local `uv run` hook? [Compare two locked releases on one tool](../examples/uv-pre-commit/README.md)
before upgrading. A local hook follows your project dependency. The remote hook
below uses its own revision.

Add this entry to the `repos` list in `.pre-commit-config.yaml`, preserving any
other hooks:

```yaml
repos:
  - repo: https://github.com/hermes-labs-ai/lintlang
    rev: v0.10.0
    hooks:
      - id: lintlang
```

Then install and exercise the hook:

```bash
pre-commit install
pre-commit run lintlang
pre-commit run lintlang --all-files
```

The hook natively selects pre-commit's own changed-file list, filtered to a
conservative `files:` regex that matches only recognized agent-instruction
paths: `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `SKILL.md`, or `.windsurfrules` at any depth;
`agent.yaml`/`.yml`/`.json`; `.mcp.json` or `mcp.json`;
`.github/copilot-instructions.md`;
`*.instructions.md` under `.github/instructions/`; and `*.mdc` (Cursor
rules) at any depth. It runs — and scans every changed file that
matches — only when a commit or `--all-files` touches one of those paths; it
does not run unconditionally on unrelated commits, and it does not need a
configured path for that default behavior.

With the `v0.10.0` pin above, use the [explicit-path check for Codex overrides](codex-instruction-overrides.md).
The source hook in this checkout also selects `AGENTS.override.md` by name and
Markdown under `.claude/rules/`. The [project rules setup](#claude-code-project-rules)
shows how to opt into that layout with the released hook.

An explicit `args:` entry is optional, and it is not a way to override the
hook's selection. pre-commit appends the changed
filenames *after* `args`, so adding a path there does not replace the hook's
selection — it scans that path **in addition to** each changed file, and a
flag placed after a path still applies to the whole invocation. To pin
the hook to one fixed path regardless of what changed, set all three
settings, which is useful when your repository's canonical instructions live
somewhere the `files:` regex does not match:

```yaml
hooks:
  - id: lintlang
    args: [AGENTS.md]
    pass_filenames: false
    always_run: true
```

Findings are advisory by default: **a FAIL verdict does not block the
commit.** Without `--fail-on`, the scan prints the verdict and its findings
and exits 0 whatever it found, so pre-commit records the hook as passed and
the commit proceeds. Only an input error — a missing, unreadable, or
unparseable file — is nonzero without that flag. A hook that prints `FAIL`
and lets the commit through is configured, not broken.

To block HIGH or CRITICAL findings, add a
`--fail-on` argument. On the default changed-file hook, pass only the flag,
since the filenames arrive on their own:

```yaml
args: [--fail-on, fail]
```

On a pinned single-path hook like the one above, keep the explicit path
first:

```yaml
args: [AGENTS.md, --fail-on, fail]
```

Use `review` instead of `fail` to include MEDIUM findings. Configured input
errors remain blocking either way. The [baseline guide](baselines.md) explains
how to acknowledge an existing backlog without broad rule suppression.

When a hook appears not to run, check that pre-commit is installed for this
checkout and run it explicitly. Reproduce a finding with the same standalone
CLI path and flags. To remove this integration, remove only the LintLang entry
from `.pre-commit-config.yaml`; do not uninstall other hooks that the repository
still uses.

### Review the complete Git index

Use this check when an edit to one instruction could contradict a file that
didn't change. With Git, Python 3.10+ and pre-commit installed, copy the
[managed hook configuration](../examples/pre-commit-index/.pre-commit-config.yaml)
to `.pre-commit-config.yaml` in your repository root. If you already have
hooks, add just the repository entry under `repos`. Keep the full commit pin.
The published 0.10.0 CLI lacks `--git-index`.

```sh
pre-commit validate-config
pre-commit run lintlang-index
```

The first run downloads the pinned source and installs LintLang in
pre-commit's own environment. The scan runs offline. To enable the
check at commit time, run `pre-commit install`. The `lintlang-index`
alias runs the same `lintlang` hook with filename passing disabled and
`always_run: true`. It checks the whole index even for an unrelated change
or a deletion. Existing findings at MEDIUM or higher block commits.
For advisory findings, remove `--fail-on, review` from `args`. Input errors
still block, including removal of the last discoverable instruction.

For example, suppose the committed `AGENTS.md` and `CLAUDE.md` both say
`Always ask before sending email.` Stage a change to `Never ask before
sending email.` in `CLAUDE.md` alone. The command reports O1 and exits 1.
Even if you repair the working copy, the conflict remains in the index
until you stage the repair.

To try that example from a LintLang checkout, run
`python -I -S examples/pre-commit-index/check.py`. It creates a temporary
repository, checks the clean pair, confirms the staged conflict blocks
and stages the repair. It leaves your repository's hooks alone.

If you already have a source CLI on your PATH, you can instead run
`lintlang scan --git-index --orchestration --fail-on review` at the
repository root or use this local hook.

```yaml
repos:
  - repo: local
    hooks:
      - id: lintlang-index
        name: Check staged instructions together
        entry: lintlang scan --git-index --orchestration --fail-on review
        language: system
        pass_filenames: false
        always_run: true
        verbose: true
```

The scan reads local Git blobs for discovery candidates and the indexed
root `.lintlangignore` into a private temporary directory. It includes
unchanged tracked instructions and omits unstaged edits, untracked files,
deletions, intent-to-add placeholders, symlinks and submodule contents.
An unmerged index, a symlinked ignore file or an unavailable candidate blob
stops the check. Normal discovery exclusions apply. Use `--also-discover`
for custom names and `--require-directive` to catch a missing rule.

Use this mode for a single shared instruction set. Run a separate scan for
independent workspaces. Keep explicit paths, stdin, `--discover`, `--fix`
and baselines out of this command.

## Dev Containers

To try the CLI in your browser, [open the LintLang Codespaces setup](https://codespaces.new/hermes-labs-ai/lintlang?devcontainer_path=.devcontainer%2Flintlang%2Fdevcontainer.json)
and create a codespace with the **Try LintLang** configuration. In its terminal,
run `lintlang --version` and `lintlang scan -- samples/clean_config.yaml`.

Copy the `features` entry from the [pinned Dev Container example](../integrations/devcontainer/examples/published-feature/.devcontainer/devcontainer.json)
into your repository's `.devcontainer/devcontainer.json`, preserving its other
entries. Both examples request LintLang 0.10.0 from PyPI with the `version` option.
The HTTPS URL selects Feature 1.1.0, whose default scanner remains 0.9.0.
Its [SHA256SUMS](https://github.com/hermes-labs-ai/lintlang/releases/download/devcontainer-v1.1.0/SHA256SUMS)
records the archive digest. The example uses a pinned Python base image; the
Feature installs LintLang in a separate distribution-Python virtual environment.

Rebuild an existing container in your Dev Container host to apply the new
Feature. With Docker running and the Dev Container CLI installed, run these
commands from your repository root. Replace `AGENTS.md` with the path to your
instruction file relative to the workspace root inside the container.

```bash
devcontainer up --workspace-folder .
devcontainer exec --workspace-folder . lintlang --version
devcontainer exec --workspace-folder . lintlang scan -- AGENTS.md
```

Inspect the findings and rescan after editing the file. Add `--fail-on fail`
before `-- AGENTS.md` when you want HIGH or CRITICAL findings to exit 1. With
0.10.0, this gate also fails if a directory contains a Python file that cannot
be read as UTF-8, even when the other files pass. The Feature installs the CLI.
You choose when to run the scan.

## Claude Code project rules

Use `.claude/rules/` for shared project instructions. Claude Code reads nested
`.md` files and can load a rule only for file patterns listed in its YAML
`paths` field. [Claude Code project rules](https://code.claude.com/docs/en/memory#organize-rules-with-clauderules)

With LintLang 0.10.0, name the rule you want to check. Run the same command
after editing it. For example, a rule containing `Retry until success.`
reports H2. Set an attempt limit and specify what happens if it is reached.

```bash
uvx --isolated --from lintlang==0.10.0 lintlang scan --fail-on fail -- .claude/rules/backend/retries.md
```

For recurring checks, add this hook to the `repos` list in
`.pre-commit-config.yaml`. Keep a separate `lintlang` hook entry if you also
use the standard filter for other instruction files.

```yaml
repos:
  - repo: https://github.com/hermes-labs-ai/lintlang
    rev: v0.10.0
    hooks:
      - id: lintlang
        name: Lint Claude Code project rules
        files: '^(?:[^/]+/)*\.claude/rules/(?:[^/]+/)*[^/]*\.md\Z'
        args: [--fail-on, fail]
```

Run `pre-commit install` once. Stage a new or edited rule and run
`pre-commit run lintlang`, or use `pre-commit run lintlang --all-files` to
check every tracked rule.

From a current source checkout, `lintlang scan --discover .` includes project
rules at every depth. It checks each rule's body. Review any cross-file findings
against the paths where those rules apply.

## GitHub Copilot project agents

Keep project profiles in `.github/agents/`. Copilot CLI loads `.agent.md`
and `.md` files there, including subdirectories. Each profile has a
description and instructions for the agent. A display name is optional.
Copilot CLI skips dot-prefixed files and folders inside that directory.
[GitHub Copilot project agents](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/create-custom-agents-for-cli)

With LintLang 0.10.0, name the profile to check its instructions. For example,
`Retry until success.` reports H2. Set a retry limit, specify the outcome
when the limit is reached, and run the same check after the edit.

```bash
uvx --isolated --from lintlang==0.10.0 lintlang scan --fail-on fail -- .github/agents/reviewer.agent.md
```

For recurring checks on 0.10.0, add the following hook entry to the
`repos` list in `.pre-commit-config.yaml`. Keep a separate entry for the
default LintLang filter if you use it to scan other instruction files.

```yaml
repos:
  - repo: https://github.com/hermes-labs-ai/lintlang
    rev: v0.10.0
    hooks:
      - id: lintlang
        name: Lint Copilot project agents
        files: '^(?:[^/]+/)*\.github/agents/(?:[^/.][^/]*/)*[^/.][^/]*\.md\Z'
        args: [--fail-on, fail]
```

Run `pre-commit install` once. After staging a profile edit, run
`pre-commit run lintlang` to see finding locations. Use
`pre-commit run lintlang --all-files` to check tracked profiles.

From a current source checkout, `lintlang scan --discover .` and the default
pre-commit hook include project agent profiles. LintLang checks the profile
description and body. Copilot still controls profile registration and tool
access.

## Native host integrations

Install the native integration only when you want feedback inside that host.
The linked guides own their installation commands, payload boundaries,
verification, and removal; scanning a host's Markdown instruction file requires
none of these plugins.

- Install LintLang from the [VS Code Marketplace](https://marketplace.visualstudio.com/items?itemName=hermes-labs-ai.lintlang)
  or [Open VSX](https://open-vsx.org/extension/hermes-labs-ai/lintlang).
  In VS Code you can also run `code --install-extension hermes-labs-ai.lintlang`.
  CLI 0.10.0 requires extension 0.9.4 or later for editor protocol 1.
  [Install the CLI in a CPython 3.10+ environment](../integrations/vscode/README.md#setup)
  and set `lintlang.pythonPath` in User Settings.
  In a trusted local workspace, run **LintLang: Scan Active Instruction File**.
  To check unsaved edits to a Claude Code project subagent in `.claude/agents/`,
  use extension 0.9.5 or later with CLI 0.10.0. If your store or installed
  extension is still on an older version, save the file and run
  `lintlang scan .claude/agents/reviewer.md` from the project root with CLI 0.10.0.
  Substitute your subagent's filename.
- Use **Copy** on the Grok Build Directory listing. For the Grok Build
  Terminal UI, save the complete skill, including its license, to
  `~/.grok/skills/lintlang-audit/SKILL.md`. Use LintLang 0.9.0 on PATH or the
  skill's pinned `uvx` fallback with Python 3.10+ to audit a file you name.
  [Grok Build Directory listing](https://grok-build.directory/plugins/lintlang)

With CLI 0.10.0, `lintlang scan --discover` also selects
[project Claude Code subagents](https://code.claude.com/docs/en/sub-agents)
in `.claude/agents/`, including nested `.md` definitions. Discovery requires
YAML front matter at the start of the file with a subagent name and a nonempty
description. Helper prose and incomplete templates stay out of this selection.
Discovery reports an input error when it cannot read a candidate file.
For nested definitions, LintLang checks the body with the existing Markdown
parser. Selection-description checks apply to discovered direct children of
`.claude/agents/`, and to explicit paths that include that directory.
With released LintLang 0.9.0, use an explicit path such as
`lintlang scan .claude/agents/reviewer.md`.

The [Claude Code plugin](../integrations/claude-code/README.md) has two distinct
surfaces: an on-demand `lintlang-audit` skill for a named file and an automatic
`PostToolUse` hook for supported edits. The
[Cursor marketplace package](../integrations/claude-code/README.md#use-in-cursor)
exposes that portable audit skill on request. The
[GitHub Copilot CLI plugin](../integrations/copilot-cli/README.md) provides an
on-demand `lintlang-audit` skill for a named file. The
[Pi skill](#pi) installs from this repository as a Git package. The
[Gemini extension](gemini-cli-extension.md) runs its bundled LintLang
scanner in an isolated uv environment. The verified Gemini CLI 0.72.0 setup
[shows a skill-name mismatch and clears it after correction](gemini-cli-extension.md#try-a-finding-and-repair).

The [OpenCode guide](../integrations/opencode/README.md) covers both the V2.4.5
server plugin and the V1.18.27 legacy adapter. Follow the scanner requirements for your installed adapter. Older pinned
installers may require exactly LintLang 0.9.0 on the server's PATH. In a scratch project, use direct
`write` with an absolute path to create `ticket-lookup/SKILL.md` with a different
frontmatter name. The tool result shows `H1.9`. Use direct `edit` at the same
path to match the name to `ticket-lookup` and confirm the guidance clears.
V2 checks first writes with matching creation metadata and file content, and
edits with changed-file metadata. Ordinary `write` overwrites, `patch`, and
nested Code Mode calls are outside this coverage.

### Audit a named Cursor rule

In a scratch project, save this as `.cursor/rules/reviewer.mdc`:

```md
---
name: reviewer
---
Review a proposed change for missing test coverage.
```

From the project root, scan that exact file with the released CLI:

```bash
uvx --from lintlang==0.10.0 lintlang scan --format json -- .cursor/rules/reviewer.mdc
```

Expect `FAIL` with `H1.1` for the missing description. Add
`description: Use when reviewing a proposed change for missing test coverage.`
under `name` and run the command again. The repaired fixture returns `PASS`.
The scan is advisory by default, so check `verdict` and `input_error` in the
report. To make a `FAIL` verdict exit 1 in CI, add `--fail-on fail` before `--`.

If you use Agentic Awesome Skills, its
[v22.0.0 audit skill](https://github.com/sickn33/agentic-awesome-skills/tree/v22.0.0/skills/lintlang-audit)
has its own scanner pin for named Cursor rule files. The standalone command
above works without an editor integration or model call.

## Agent Package Manager

To see missing tool and argument descriptions alongside a native audit,
[import LintLang findings as APM notes](../examples/apm-advisory/README.md).
The example keeps the original SARIF level in each message and stops the
import for reported gaps or a mismatch in tool count, paths or names.

Teams using Microsoft APM can share the LintLang skill across Codex and Claude
Code. The [working manifest and lockfile](../examples/apm-team-skill/README.md)
pin one reviewed skill and show how to restore it in a fresh checkout and run
the released LintLang scanner on a named file.

## Pi

Share the LintLang skill with a team through Pi's project settings. Review the
[LintLang 0.10.0 skill source][pi-skill] and project configuration before granting
trust. Run the pinned installation command from your repository root.

```bash
pi install git:github.com/hermes-labs-ai/lintlang@cdc8a88c1fb212a5384728ab0a2f5e4ca74107c9 -l --approve
```

Review the change to `.pi/settings.json` and commit the package declaration with
your project. In a fresh clone, teammates start Pi from the repository root
and grant trust after reviewing the project configuration. `--approve` grants
trust for one invocation. In the native Pi 1.8.0 check, a fresh agent directory
saw `skill:lintlang` from the project package after trust at the repository root.
Untrusted startup and startup from a nested directory did not load it in that
check.

Invoke `/skill:lintlang` and name an instruction file. The skill checks for
`lintlang` on PATH, then tries `uvx --from lintlang==0.10.0`. The latter can
download the scanner on first use. If neither works, the skill gives a pip
installation command. Confirm that Pi runs the scanner and inspect the JSON
verdict before acting on the result. The scan is local and advisory. The
Pi 1.8.0 check invoked the v0.9.0 skill with `/skill:lintlang` and ran its
pinned scanner through Pi's shell tool on a public DeerFlow example. It returned
`H1.9` before the correction and `PASS` after it.

If you previously copied the skill into `~/.pi/agent/skills/lintlang/` or
`.pi/skills/lintlang/`, check which source Pi loads. In Pi 1.8.0, a hand-copied
skill in either location took precedence over the trusted project package.
Move only your old hand-copied LintLang skill directory to a backup outside Pi's
discovery paths, then restart Pi and confirm it loads the project package.

For personal scope, run the same install command without `-l --approve`.
To upgrade, change the pinned source ref in the appropriate settings file to
a reviewed commit and follow [Pi package management](https://docs.pi.dev/latest/packages).
Use `pi remove git:github.com/hermes-labs-ai/lintlang -l --approve` from the
trusted project root to remove the shared declaration, or omit `-l --approve`
to remove a personal package. See the [LintLang Pi guide](https://lintlang.ai/integrations/pi)
for the named-file workflow.

[pi-skill]: https://github.com/hermes-labs-ai/lintlang/blob/cdc8a88c1fb212a5384728ab0a2f5e4ca74107c9/skills/lintlang/SKILL.md

## OpenClaw

Install the [LintLang 0.10.0 skill][openclaw-skill] in a fresh OpenClaw
workspace. Put LintLang 0.10.0 or `uvx` on the Gateway host's PATH. If a
sandbox or separate node runs the scan, make the runner available there too.
With `uvx`, the first fetch of LintLang 0.10.0 can require network access.
Scans run locally without a model call.

```bash
git clone --branch v0.10.0 --depth 1 https://github.com/hermes-labs-ai/lintlang.git lintlang-source
openclaw skills install ./lintlang-source/skills/lintlang --as lintlang
openclaw skills info lintlang --json
```

Look for `source: openclaw-workspace` and `eligible: true`. OpenClaw
2026.12.21 reported both with LintLang 0.10.0 on PATH. This checks local
discovery only. If the Gateway refresh fails, the skill can still appear
here. Confirm the scan result in the session before relying on it.

### Verify one scan

Start with a fresh test workspace with the skill installed. Save the
[unclear catalog fixture][openclaw-unclear-fixture] there as `catalog.json`.
Use an installed LintLang 0.10.0 runner on the host where OpenClaw executes
commands. The tool must be permitted by that agent's
[OpenClaw exec approvals][openclaw-exec-approvals]. For a restricted test, keep
the existing policy and use only a runner approved for this fixture.

Give the session the exact command. Replace the example path with the absolute
path to your approved runner.

```text
Read skills/lintlang/SKILL.md in this workspace. Run this exact command from the
workspace, without a version check or extra shell commands:

/path/to/approved/lintlang scan --format json -- catalog.json

Report the scanner's verdict and finding codes from its JSON. If the command
cannot run, report that the scan is unavailable.
```

Check the exec result for `FAIL` with `H1.1`. For the clean control, save the
[clear catalog fixture][openclaw-clear-fixture] as `catalog.json` and repeat. Expect
`PASS` with no findings. The scan is advisory, so both fixture commands exit
zero. If execution is denied, check the selected agent, the runner path on the
execution host, and the agent's approval for the exact command.

LintLang 0.10.0 produced both results when run directly in the workspace.
An earlier session with OpenClaw 2026.12.2, LintLang 0.9.0 and local
Qwen 3.5 4B ran both commands when the prompt
supplied the exact command and a fixture-only runner was approved. A prompt that
only named the skill and the fixture did not reach the scanner in this test.
Use the exec result to confirm that a scan ran before relying on the reply.

[openclaw-skill]: https://github.com/hermes-labs-ai/lintlang/blob/cdc8a88c1fb212a5384728ab0a2f5e4ca74107c9/skills/lintlang/SKILL.md
[openclaw-exec-approvals]: https://github.com/openclaw/openclaw/blob/v2026.12.2/docs/tools/exec-approvals.md
[openclaw-unclear-fixture]: https://raw.githubusercontent.com/hermes-labs-ai/lintlang/0cb8c6c06992cbd29926951d3ce43dd5a311b489/integrations/goose/samples/unclear.json
[openclaw-clear-fixture]: https://raw.githubusercontent.com/hermes-labs-ai/lintlang/0cb8c6c06992cbd29926951d3ce43dd5a311b489/integrations/goose/samples/clear.json

## QwenPaw

In QwenPaw 2.3.0.post1, open **Settings → Skill Pool → Add Skill → Browse
Market**. Select **ClawHub**, search for `lint agent instructions`, and review
the [LintLang skill published by `roli-lpci`](https://clawhub.ai/roli-lpci/skills/lintlang).
Check that the **Install URL** ends in `/roli-lpci/skills/lintlang`, then choose
**Save** to add it to the pool. You can also use these native CLI commands.

```bash
qwenpaw skills install https://clawhub.ai/roli-lpci/skills/lintlang --pool
qwenpaw skills list --pool
```

In the pool, choose **Broadcast to Agents**. Select the newly listed skill
and only the intended workspace. In that workspace, confirm **Installed
from → ClawHub** in the skill details.

Check the version in the installed skill. [ClawHub skill 1.0.4](https://clawhub.ai/api/v1/skills/lintlang/file?path=SKILL.md&version=1.0.4)
requires Python 3.10+ and LintLang 0.10.0. In the agent's environment,
choose the first runner that prints exactly `lintlang 0.10.0`.

1. Check `lintlang --version` on PATH.
2. If the command is missing or the version differs, try
   `uvx --from lintlang==0.10.0 lintlang --version`. The first run may download
   the package into the uv cache. The scan runs offline.
3. If neither works, the skill stops and shows you
   `python -m pip install lintlang==0.10.0`. If you install it in the agent's
   Python environment, repeat the version check.

In the selected workspace, replace the path below with your YAML tool
definition's path.

> Audit `path/to/tools.yaml` with LintLang. Report the runner version, structural
> verdict and any finding codes.

The skill runs `lintlang scan --format json -- path/to/tools.yaml` or
`uvx --from lintlang==0.10.0 lintlang scan --format json -- path/to/tools.yaml`.
Review the findings before deciding whether to edit the file.

## Hermes Agent

On Hermes Agent 0.23.6 or later, install the managed plugin from the LintLang repository:

```bash
hermes plugins install hermes-labs-ai/lintlang/integrations/hermes-agent --enable
hermes plugins list
```

Approve the Python dependency prompt and start a fresh Hermes session. Check
that `lintlang` appears as enabled. The plugin asks Hermes to install the released
0.10.0 scanner into its managed environment. To find the package's exact version
pin, see the [plugin manifest](../integrations/hermes-agent/plugin.yaml).
The shorter catalog install selects a separately pinned revision. See the
[output description example](../integrations/hermes-agent/README.md#try-an-output-description)
for a check that requires the 0.10.0 scanner.

If you supply Hermes Agent's Python environment yourself, declare LintLang in
that environment and enable `lintlang` in the profile's plugin settings.
The scanner exposes a `hermes_agent.plugins` entry point for that installation
model. Use the managed plugin above when Hermes selects and rebuilds its own
Python environment. [Hermes packaging guide](https://hermes-agent.nousresearch.com/docs/developer-guide/plugins#distribute-via-pip)

The hook checks existing changed files whose names or locations identify agent
instructions, prompts, skills, tools, or agent configuration. It is not a scan of
every changed source file. It runs only for a coding turn's first verification
attempt. PASS and REVIEW do not interrupt that turn; FAIL or ERROR on an eligible
file requests one continuation with a reproduction command. Later attempts do
not repeatedly hold the turn open.

To reproduce a finding separately with the same released scanner, run
`uvx --from lintlang==0.10.0 lintlang scan <path> --fail-on fail` on the named input.
Use `hermes plugins disable lintlang` to turn off the hook. The implementation boundary is recorded in
[the adapter](../src/lintlang/integrations/hermes_agent.py) and
[its tests](../tests/test_hermes_agent_integration.py).

## MegaLinter

With a multi-linter Docker image and default checks, append the
[LintLang descriptor](../mega-linter-plugin-lintlang/README.md#configure) to
`PLUGINS` in `.mega-linter.yml`. Starting a new `ENABLE_LINTERS` list can turn off
unrelated checks. If you already restrict the run with `ENABLE` or
`ENABLE_LINTERS`, include `AI_LINTLANG` as needed and preserve inherited entries.
Verify that the previous checks still run alongside LintLang.

The [MegaLinter guide](../mega-linter-plugin-lintlang/README.md) covers file
selection, runtime installation, failure behavior and an isolated native trial.

## Public ecosystem references

These public artifacts were checked on 18 September 2026 unless dated below. Usage,
packaging, and catalog entries are different kinds of evidence. None is an
endorsement, an accuracy measurement, or a claim of broad production adoption.
Historical third-party pins are evidence of those artifacts, not installation
recommendations for the current package.

| Public source | Observed evidence | Boundary |
| --- | --- | --- |
| Agent Platform [local hook](https://github.com/developmentmachine/agent-platform/blob/6db76a90c9d70dbec7a866a80f4deef507969cb9/.pre-commit-config.yaml) and [lockfile](https://github.com/developmentmachine/agent-platform/blob/6db76a90c9d70dbec7a866a80f4deef507969cb9/uv.lock) | Checked 16 December 2026. The hook runs `uv run lintlang scan --fail-on fail` and the lockfile selects 0.2.2. | Shows configuration only. Execution and upgrade status are unknown. |
| Character.AI Larch [CI requirements](https://github.com/character-ai/larch/blob/ef7ee4b7f946f29fa51981f5422a1a93e83c79a7/.github/workflows/requirements-agent-linters.txt) and [linting reference](https://github.com/character-ai/larch/blob/210d08a8f6c1b0dd14c27b709c66471bd31a5636/docs/linting.md) | Pins `lintlang==0.3.1`; documents recurring agent-instruction CI with a HIGH/CRITICAL gate | Public repository usage, not an organization-wide deployment claim |
| MegaLinter [plugin catalog](https://github.com/oxsecurity/megalinter/blob/baf2c7a3432b670096a293dc7512848b5e5db349/docs/plugins.md) | Lists the LintLang external plugin as `AI_LINTLANG` | Catalog inclusion, not a built-in default or endorsement |
| [Awesome Gemini CLI](https://github.com/Piebald-AI/awesome-gemini-cli/blob/19ee73879458321ea19803d5349bc1341a972eff/README.md) | Lists LintLang and its Gemini CLI extension | Discovery listing, not additional host verification |
| [Best of Python Dev](https://github.com/ml-tooling/best-of-python-dev/blob/71e4fe7dbc62d3f6fa2ed5ef7f43245fb5f15349/projects.yaml) | Includes LintLang in its linter catalog | Catalog record, not evidence of detector quality |
| [Awesome Hermes Skills](https://github.com/ZeroPointRepo/awesome-hermes-skills/blob/786e092c02e428a09aff61b0381fc11395b7e0a0/README.md) | Includes a LintLang reference | Community listing, separate from the native hook contract above |
| [Haven overlay metadata](https://github.com/thehaven/haven-overlay/blob/d052d950b05389fcd7c8f22939033319a5aec348/dev-util/lintlang/metadata.xml) | Package metadata names this repository as upstream | An unofficial Gentoo overlay, not official Gentoo distribution support |

Research provenance is a separate question; see [Research and design lineage](research.md).
For detector behavior and machine-readable contracts, use the
[technical reference](../llms-full.txt). Return to the [README](../README.md) for
product scope and the main documentation index.
