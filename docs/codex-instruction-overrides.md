# Check the instruction file Codex actually uses

[Codex](https://learn.chatgpt.com/docs/agent-configuration/agents-md) checks each directory from the project root to its working directory. In CLI 0.178.0 even an empty `AGENTS.override.md` takes precedence over `AGENTS.md` in the same directory. Your project can also configure fallback filenames. Start a new Codex session after changing a file it loads.

## When Codex misses the end of AGENTS.md

In a replay of [Next.js at 72f55c3](https://github.com/vercel/next.js/tree/72f55c3df6c410c0410349876ff5bd31dd9cf521/turbopack), LintLang 0.10.0 reported `PASS` for [the Turbopack guide](https://github.com/vercel/next.js/blob/72f55c3df6c410c0410349876ff5bd31dd9cf521/turbopack/AGENTS.md?plain=1#L22). [The root guide](https://github.com/vercel/next.js/blob/72f55c3df6c410c0410349876ff5bd31dd9cf521/AGENTS.md) returned `REVIEW`, mostly for README references unrelated to the cutoff. Our copy contained only the two guides, so a full checkout may differ.

Starting Codex in `turbopack/` put only **1,805 of the nested guide’s 6,303 bytes** in the initial request. A scan checks the files you supply. Codex shares its default 32 KiB project instruction budget across directories.

### Check a required line from source

Install the source checkout with `pip install -e .`. Run this small example from the checkout root.

```sh
lintlang coverage samples/fixtures/startup --harness codex --cwd docs --max-bytes 66 --require docs/AGENTS.md 'Never edit published versions directly.'
lintlang coverage samples/fixtures/startup --harness codex --cwd docs --require docs/AGENTS.md 'Never edit published versions directly.'
```

The root uses 40 bytes. The first command leaves 26 for the nested guide. Even though the beginning of the warning fits, the rest of line 2 falls outside the budget. The second command uses the default 32 KiB and reports the complete line. Both commands exit 0. In a real project, move the warning earlier or move long examples out of the startup path and rerun with the original limit.

Start a separate check for each launch directory. Choose a unique marker including the important words and any negation. Use a public marker because command lines can be logged. For a project with a Claude-only guide in `services/`, compare the following configurations.

```sh
lintlang coverage . --cwd services --harness codex --require services/CLAUDE.md 'Register tools in app.py.'
lintlang coverage . --cwd services --harness codex --fallback CLAUDE.md --require services/CLAUDE.md 'Register tools in app.py.'
lintlang coverage . --cwd services --harness claude-code --warn-bytes 32768 --require services/CLAUDE.md 'Register tools in app.py.'
```

A fallback changes selection only where neither Codex filename wins. A team warning threshold never clips the Claude Code estimate. See the [profile limits](../llms-full.txt#startup-guide-coverage-from-source) before interpreting a difference.

Check the text separately. `lintlang scan AGENTS.md --patterns H4` can flag dangling links such as a deleted decision index under an existing directory. Use `scan --require-directive` for a missing prose rule across whole documents. Neither check says whether that rule fits at startup. During review, use the trusted base's checker and expectations against the proposed files as data. Never start a harness in an untrusted checkout to confirm a prediction.

### Check your working directory

From the repository root, substitute the actual files for the directory where you start Codex. List one selected file per level, root first, including any intermediate guides. Check overrides, custom filenames and your configured `project_doc_max_bytes` first.

```sh
wc -c AGENTS.md turbopack/AGENTS.md
uvx --isolated lintlang==0.10.0 scan --orchestration AGENTS.md turbopack/AGENTS.md
```

The first command counts bytes. The second uses [uv](https://docs.astral.sh/uv/) to run LintLang, including its check for direct contradictions. It may download the package. That release does not calculate the startup cutoff.

Here the [default limit](https://learn.chatgpt.com/docs/agent-configuration/agents-md) leaves `32,768 − 30,963 = 1,805` bytes after the root file. To see the last lines inside that budget locally, run:

```sh
head -c 1805 turbopack/AGENTS.md | tail -n 3
```

Use the remaining byte count for your file. If earlier files already fill the budget, none remains. The preview prints local instructions and can end inside a character. Keep it private.

### Verify the cutoff in Codex

For a direct check, pick a distinctive phrase near the end of the last guide. Start in the directory where you work and run `codex debug prompt-input`. Look for the phrase in the relevant instruction block. This can print private context from other files too. Use a private terminal and keep the output out of CI logs and issue reports.

Move essential rules before long examples. Put examples in a linked file and check the agent opens it when needed. Alternatively, raise the limit for your environment. Start a fresh session in the same directory after either change.

### What reached the first request

We copied only the selected guides, keeping their original paths, into separate minimal Git repositories. We started Codex CLI 0.162.1 in each directory with a clean Codex home and compared the first request at a local endpoint with the source bytes. No model ran. Every file below fit individually.

| Start directory at the tested revision | Combined bytes | Final guide bytes in request / on disk |
| --- | ---: | ---: |
| [Next.js · turbopack](https://github.com/vercel/next.js/blob/72f55c3df6c410c0410349876ff5bd31dd9cf521/turbopack/AGENTS.md) | 37,266 | 1,805 / 6,303 |
| [Apache Superset · docs](https://github.com/apache/superset/blob/34bfc08d5382664024ce0a1412559c383371516b/docs/AGENTS.md?plain=1#L479-L503) | 39,194 | 13,149 / 19,575 |
| [OpenCode · packages/desktop](https://github.com/anomalyco/opencode/blob/2e3ad81738ccdd59cb1f4d9455fba96b24e32757/packages/desktop/AGENTS.md) | 40,644 | 12,601 / 20,477 |
| [DeepSeek Harness · packages/client](https://github.com/deepseek-ai/deepseek-harness/blob/5cbf6b8d614020bb10f4c1343b0f26c61a40767f/packages/client/AGENTS.md) | 40,740 | 10,745 / 18,717 |
| [AutoGPT · autogpt_platform/backend](https://github.com/Significant-Gravitas/AutoGPT/blob/985cf6eeb973637f7b77c41e94830c247014b891/autogpt_platform/backend/AGENTS.md) | 42,513 | 8,093 / 17,838 |

The DeepSeek Harness and AutoGPT totals also include `packages/AGENTS.md` and `autogpt_platform/AGENTS.md`, respectively.

With `project_doc_max_bytes = 65536`, all five sets reached the first request in full. The local `codex debug prompt-input` previews in CLI 0.162.1 and 0.177.4 matched the final guide byte counts at both limits. These examples were selected because the combined files exceeded the default. They show what was available at startup. An agent can still read a file later.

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
