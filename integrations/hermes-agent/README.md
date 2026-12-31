# LintLang for Hermes Agent

LintLang adds a bounded `pre_verify` check for changed agent instructions and configuration. It requires Hermes Agent 0.23.6 or later. Hermes Labs develops this plugin independently of Nous Research.

## Install

Choose one route per profile. The [Hermes Agent v1.1.2 catalog](https://github.com/NousResearch/hermes-agent/blob/v1.1.2/plugin-catalog/lintlang.yaml) pins [revision `41bd7ac`](https://github.com/hermes-labs-ai/lintlang/blob/41bd7ac54ddac7c29eac83df5ff5e221721c7a03/integrations/hermes-agent/plugin.yaml) with LintLang 0.10.0. Other catalogs can pin a different revision.

```bash
hermes plugins install lintlang --enable
hermes plugins list
```

To install directly from this repository instead, run these commands in a terminal.

```bash
hermes plugins install hermes-labs-ai/lintlang/integrations/hermes-agent --enable
hermes plugins list
```

The plugin requests LintLang 0.10.0 from PyPI. When Hermes asks whether to prepare that dependency, review the request and answer `y` if you approve.

Check the `lintlang` row in `hermes plugins list`. See [how Hermes Agent enables plugins](https://hermesagent.com/docs/user-guide/features/plugins#plugins-are-opt-in-with-a-few-exceptions). In a noninteractive shell, Hermes Agent 1.0.3 can report `Installed` and leave the plugin disabled. If the row says `not enabled`, run `hermes plugins enable lintlang` in a terminal and check the list again. Start a fresh Hermes session once the plugin is enabled.

## Try an output description

Check the installed version first. The [older 0.9.1 build](https://github.com/hermes-labs-ai/lintlang/blob/0eb8715d936c1a2f0888e80fa7d233b110ee4c89/integrations/hermes-agent/plugin.yaml) skips descriptions inside MCP output schemas, so it misses the finding below.

In a disposable project, use this fictional `tools-list.json` as a changed file in a coding turn.

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "result": {
    "tools": [{
      "name": "train_departure",
      "description": "Return the listed departure time for one train number and date.",
      "inputSchema": {"type": "object"},
      "outputSchema": {"type": "object", "description": "Retry until successful."}
    }]
  }
}
```

With LintLang 0.10.0, the first verification requests one correction for H2, an unbounded retry. Change the output description to `Retry once, then stop.` and compare the results locally.

```bash
uvx --from lintlang==0.10.0 lintlang scan tools-list.json --fail-on fail
```

The original returns FAIL (exit 1) and the edit returns PASS (exit 0). The check reads the saved definition without calling the train service.

To see the same rule on a shorter prompt, [open the H2 example in the LintLang playground](https://lintlang.ai/playground?example=rule-h2#workbench). Choose **Run scan**, then **Load an example fix** and scan again.

## Checks and local access

At the first verification attempt of a coding turn, the hook receives changed paths from Hermes Agent. It scans existing regular files whose names or locations indicate agent instructions, prompts, skills, tools, or agent configuration. Examples include `AGENTS.md`, `CLAUDE.md`, `SKILL.md`, agent or prompt directories, and JSON or YAML tool schemas. It scans those changed files and no repository-wide file set.

The hook uses the changed paths supplied by Hermes Agent. The adapter does not invoke Git to enumerate files. The underlying LintLang scanner may use read-only `git -C <repo> ls-files -z` during H4 relative-reference checks in a Git checkout to resolve tracked path names. It reads selected file contents locally and does not read every tracked file's contents for that check.

## Continuation behavior

`PASS` and `REVIEW` do not interrupt the turn. An eligible `FAIL` or `ERROR` requests one continuation with a reproduction command. Its message can include paths and diagnostics for up to five files, then a summary of additional inputs. Diagnostics can include text copied from a scanned file. Hermes Agent may pass the continuation into the configured model's context. Later verification attempts do not trigger another continuation.

The hook and scan make no model or network calls. They request no credentials, send no telemetry, and start no background jobs. Installing the plugin downloads its source and the pinned LintLang package from GitHub and PyPI.

To reproduce a finding outside Hermes with [uv](https://docs.astral.sh/uv/), run the same scanner version on the reported file. Replace `path/to/AGENTS.md` with its path.

```bash
uvx --from lintlang==0.10.0 lintlang scan path/to/AGENTS.md --fail-on fail
```

A clean scan reports the result of the static checks that ran.
