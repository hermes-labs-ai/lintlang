# LintLang for Hermes Agent

LintLang adds a bounded `pre_verify` check for changed agent instructions and configuration. It requires Hermes Agent 0.23.6 or later.

## Install

For a direct install from this repository, run these commands in a terminal. See [how Hermes Agent enables plugins](https://hermesagent.com/docs/user-guide/features/plugins#plugins-are-opt-in-with-a-few-exceptions).

```bash
hermes plugins install hermes-labs-ai/lintlang/integrations/hermes-agent --enable
hermes plugins list
```

The plugin requests LintLang 0.10.0 from PyPI. When Hermes asks whether to prepare that dependency, review the request and answer `y` if you approve.

Check the `lintlang` row in `hermes plugins list`. In a noninteractive shell, Hermes Agent 1.0.3 can report `Installed` and leave the plugin disabled. If the row says `not enabled`, run `hermes plugins enable lintlang` in a terminal and check the list again. Start a fresh Hermes session once the plugin is enabled.

The short command `hermes plugins install lintlang` uses the [Hermes Agent catalog](https://github.com/NousResearch/hermes-agent/blob/main/plugin-catalog/lintlang.yaml), which pins its own revision. Check that entry before comparing results. The [0.9.1 catalog build](https://github.com/hermes-labs-ai/lintlang/blob/0eb8715d936c1a2f0888e80fa7d233b110ee4c89/integrations/hermes-agent/plugin.yaml) does not check descriptions inside MCP output schemas. Use one install route per profile.

## Try an output description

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

With the repository plugin, the first verification requests one correction for H2, an unbounded retry. Change the output description to `Retry once, then stop.` and compare the results locally.

```bash
uvx --from lintlang==0.10.0 lintlang scan tools-list.json --fail-on fail
```

The original returns FAIL (exit 1) and the edit returns PASS (exit 0). The check reads the saved definition without calling the train service.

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
