# Integrations and ecosystem

Choose where to run the same static checks: local review, a commit/CI gate, or
bounded feedback inside an agent host. Scanning `AGENTS.md`, `CLAUDE.md`,
`GEMINI.md`, or Copilot instructions with the CLI does not install a native
plugin, validate every host-specific setting, or establish provider compatibility.

## Choose a workflow

| Integration/workflow | Trigger | Prerequisite | Advisory or blocking | Setup and limits |
| --- | --- | --- | --- | --- |
| GitHub Actions | Pull request or configured CI event | Actions enabled; committed input path | Advisory by default; opt-in finding threshold | [Advisory GitHub check](github.md#try-one-advisory-check) |
| GitHub Code Scanning | SARIF upload after a scan | Eligible repository, feature enabled, upload permissions | Scan gate and upload outcome are separate | [Code scanning](github.md#code-scanning) |
| GitLab Code Quality | Merge request and default-branch CI job | GitLab CI/CD; committed input path | Optional `--fail-on` gate | [GitLab guide](gitlab.md) |
| pre-commit | Commit hook or explicit run | pre-commit and a configured input path | Advisory by default; opt-in severity gate | [pre-commit setup](#pre-commit) |
| Vim and Neovim with ALE | Editor lint event or `:ALELint` | ALE, the example on the runtime path, and LintLang 0.9.0 | Advisory findings from the current instruction buffer | [ALE example](../examples/ale/README.md) |
| Claude Code | Supported `Write`/`Edit`; named-file audit on request | Claude Code plugin support; scanner runner | Non-blocking guidance; no file rewriting | [Claude Code guide](../integrations/claude-code/README.md) |
| Cursor | Named-file audit on request | Cursor marketplace plugin support; scanner runner | Advisory verdict; no file rewriting | [Cursor setup](../integrations/claude-code/README.md#use-in-cursor) |
| GitHub Copilot CLI | Named-file audit on request | Copilot CLI plugin support; scanner runner | Advisory verdict; no file rewriting | [Copilot CLI guide](../integrations/copilot-cli/README.md) |
| Pi | Named-file scan on request | Host-neutral agent skill; runner resolution (installed CLI, pinned `uvx`, pip) | Advisory verdict; no file rewriting | [Pi setup](#pi) |
| Gemini CLI | Successful `write_file` or `replace` | Configured Gemini CLI, uv, installed extension source | Non-blocking guidance; no file rewriting | [Gemini extension](gemini-cli-extension.md) |
| OpenCode | Supported post-edit event with an explicit changed path | Documented legacy host contract and scanner on PATH | Non-blocking guidance; no file rewriting | [OpenCode guide](../integrations/opencode/README.md) |
| OpenClaw | Named-file scan on request | Active OpenClaw workspace and a scanner runner | Advisory verdict | [OpenClaw setup](#openclaw) |
| Goose | Run a recipe against a bundled synthetic catalog | Goose CLI, a configured model provider, and LintLang | Advisory structural verdict through a read-only MCP tool | [Goose recipe](../integrations/goose/README.md) |
| Hermes Agent | First coding-turn `pre_verify` attempt | Hermes Agent 0.23.6 or a compatible later host | One continuation for eligible FAIL/ERROR inputs | [Hermes Agent setup](#hermes-agent) |
| MegaLinter | Existing MegaLinter run | External descriptor and `AI_LINTLANG` enabled | FAIL blocks; REVIEW is advisory | [MegaLinter guide](../mega-linter-plugin-lintlang/README.md) |

The CLI itself reports findings without blocking unless a threshold is requested;
input errors remain nonzero. Host hooks are not a substitute for a CI gate.
The scanner makes no model or network calls during a scan, but installation can
download dependencies and host applications retain their own provider/network
behavior. Diagnostics returned to a host are not a promise that source-derived
text never leaves that host.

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

## pre-commit

Add this entry to the `repos` list in `.pre-commit-config.yaml`, preserving any
other hooks:

```yaml
repos:
  - repo: https://github.com/hermes-labs-ai/lintlang
    rev: v0.9.0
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
paths: `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, or `SKILL.md` at any depth;
`agent.yaml`/`.yml`/`.json`; `.mcp.json` or `mcp.json`;
`.github/copilot-instructions.md`;
`*.instructions.md` under `.github/instructions/`; and `*.mdc` (Cursor
rules) at any depth. It runs — and scans every changed file that
matches — only when a commit or `--all-files` touches one of those paths; it
does not run unconditionally on unrelated commits, and it does not need a
configured path for that default behavior.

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

## Native host integrations

Install the native integration only when you want feedback inside that host.
The linked guides own their installation commands, payload boundaries,
verification, and removal; scanning a host's Markdown instruction file requires
none of these plugins.

The [Claude Code plugin](../integrations/claude-code/README.md) has two distinct
surfaces: an on-demand `lintlang-audit` skill for a named file and an automatic
`PostToolUse` hook for supported edits. The
[Cursor marketplace package](../integrations/claude-code/README.md#use-in-cursor)
exposes that portable audit skill on request. The
[GitHub Copilot CLI plugin](../integrations/copilot-cli/README.md) provides an
on-demand `lintlang-audit` skill for a named file. The
[Pi skill](#pi) installs from this repository as a Git package. The
[Gemini extension](gemini-cli-extension.md) runs bundled source in an isolated uv
environment; its recorded installation remains LintLang 0.5.3 with Gemini CLI
0.32.1. That historical tested pair is not a pin to bulk-update with the package.

The [OpenCode adapter](../integrations/opencode/README.md) targets the documented
`1.18.27` legacy `tool.execute.after` contract. It needs an explicit changed-file
path in arguments or metadata and does not infer a path hidden inside patch
text. Published type-contract evidence is not a live-host compatibility claim
for every release.

## Pi

Install the skill as a Pi package directly from this repository, pinned to a
release tag:

```bash
pi install git:github.com/hermes-labs-ai/lintlang@v0.9.0
pi list
```

Pi clones the tagged commit and discovers the one `lintlang` skill under the
conventional `skills/` package directory. The repository has no `package.json`,
so the install runs no npm step. This is a Git install; it is not an npm
package or a Pi gallery listing. Add `--local` to declare the package in project
settings instead. In a new Pi session, `/skill:lintlang` runs it on request.

The skill does not install the scanner. It uses `lintlang` from `PATH`, then
`uvx --from lintlang==0.9.0`, and otherwise relays a pip command. It reports an
advisory verdict for a file you name and does not rewrite files. Its
[verification step](../skills/lintlang/SKILL.md#verify-the-runner-without-a-checkout)
checks the runner without a checkout. Recorded installation: Pi 0.99.2
installed `v0.8.2` into an empty agent directory and listed `skill:lintlang`
from the package with no resource diagnostics. Remove it with
`pi remove git:github.com/hermes-labs-ai/lintlang`.

## OpenClaw

Install the LintLang skill into the workspace of your running OpenClaw Gateway.
Use the [LintLang 0.9.0 source release][openclaw-skill] and install its skill
directory from your checkout.

```bash
git clone --branch v0.9.0 --depth 1 https://github.com/hermes-labs-ai/lintlang.git lintlang-source
openclaw skills install ./lintlang-source/skills/lintlang --as lintlang
openclaw skills info lintlang --json
```

OpenClaw 2026.12.2 reported `source: openclaw-workspace` and `eligible: true`
in a fresh workspace with LintLang 0.9.0 on the Gateway's PATH. The skill declares
either an installed `lintlang` command or an available `uvx` as its binary
requirement. With only
`uvx` available, the skill requests LintLang 0.9.0 and the initial package
fetch can require network access. The scan itself is local and makes no model
calls.

### Verify one scan

Start with a fresh test workspace with the skill installed. Save the
[unclear catalog fixture][openclaw-unclear-fixture] there as `catalog.json`. Use an installed LintLang 0.9.0 runner on the host where OpenClaw
executes commands. The tool must be permitted by that agent's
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

OpenClaw 2026.12.2 with local Qwen 3.5 4B ran both commands when the prompt
supplied the exact command and a fixture-only runner was approved. A prompt that
only named the skill and the fixture did not reach the scanner in this test.
Use the exec result to confirm that a scan ran before relying on the reply.

[openclaw-skill]: https://github.com/hermes-labs-ai/lintlang/blob/8c624b1cc71d99b57efc92148ac8d3e05209e45c/skills/lintlang/SKILL.md
[openclaw-exec-approvals]: https://github.com/openclaw/openclaw/blob/v2026.12.2/docs/tools/exec-approvals.md
[openclaw-unclear-fixture]: https://raw.githubusercontent.com/hermes-labs-ai/lintlang/0cb8c6c06992cbd29926951d3ce43dd5a311b489/integrations/goose/samples/unclear.json
[openclaw-clear-fixture]: https://raw.githubusercontent.com/hermes-labs-ai/lintlang/0cb8c6c06992cbd29926951d3ce43dd5a311b489/integrations/goose/samples/clear.json

## Hermes Agent

On Hermes Agent 0.23.6 or later, install the managed plugin from the LintLang repository:

```bash
hermes plugins install hermes-labs-ai/lintlang/integrations/hermes-agent --enable
hermes plugins list
```

Approve the Python dependency prompt and start a fresh Hermes session. Check
that `lintlang` appears as enabled. The plugin asks Hermes to install the released
0.9.0 scanner into its managed environment. To find the package's exact version
pin, see the [plugin manifest](../integrations/hermes-agent/plugin.yaml).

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
`uvx --from lintlang==0.9.0 lintlang scan <path> --fail-on fail` on the named input.
Use `hermes plugins disable lintlang` to turn off the hook. The implementation boundary is recorded in
[the adapter](../src/lintlang/integrations/hermes_agent.py) and
[its tests](../tests/test_hermes_agent_integration.py).

## MegaLinter

The external plugin is opt-in for an existing MegaLinter installation. Add its
descriptor and `AI_LINTLANG` to your existing configuration as shown in the
[MegaLinter guide](../mega-linter-plugin-lintlang/README.md). The guide owns default
filename selection, deliberate scope overrides, runtime package installation,
and failure behavior. Its in-process tests and recorded real-container trials
are separate evidence; neither establishes runtime agent correctness.

## Public ecosystem references

These are observations of public artifacts, checked on 18 September 2026. Usage,
packaging, and catalog entries are different kinds of evidence. None is an
endorsement, an accuracy measurement, or a claim of broad production adoption.
Historical third-party pins are evidence of those artifacts, not installation
recommendations for the current package.

| Public source | Observed evidence | Boundary |
| --- | --- | --- |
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
