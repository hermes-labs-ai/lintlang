# A declared tool can still be the wrong tool

A customer asks for an itemized bill. In the [synthetic trace](profile.otlp.json),
the agent calls `get_user_info` and gets a display name. The server did declare
that tool. What would tell the agent to call `fetch_user_data` instead?

[Compare the two descriptions in the browser](https://lintlang.ai/playground?example=mcp-tools)
or replay both checks locally. Only the descriptions change between the two
[MCP Inspector](https://github.com/modelcontextprotocol/inspector) examples.
The names, schemas and recorded call stay fixed.

| Catalog | LintLang H1.6 | Agentest T5-001 |
| --- | --- | --- |
| [Original](ambiguous.json) | REVIEW · both tools describe user data | pass · the name exists |
| [Revised](clear.json) | PASS · directory lookup and billing are distinct | pass · the name still exists |

## Compare the descriptions

Run from the repository root with [uv](https://docs.astral.sh/uv/). The first
command exits 1 at the review threshold. Run the second separately. It exits 0.

```sh
uvx --from lintlang==0.10.0 lintlang scan examples/mcp-inspector/ambiguous.json --fail-on review
```

```sh
uvx --from lintlang==0.10.0 lintlang scan examples/mcp-inspector/clear.json --fail-on review
```

The revised catalog names the itemized statements in `fetch_user_data`.
The original trace still contains the wrong answer. To measure whether the
new descriptions improve tool selection, rerun the task and check what the
agent actually returns.

## Check the recorded call

Run this block from the same directory with [jq](https://jqlang.org/) and uv.
It uses temporary files and makes no model or MCP calls. The first run can
download the packages.

```sh
(
  set -eu
  tmp=$(mktemp -d)
  trap 'rm -f "$tmp/tools.json" "$tmp/report.json" && rmdir "$tmp"' EXIT
  demo=examples/mcp-inspector
  jq -e '.result' "$demo/ambiguous.json" > "$tmp/tools.json"
  uvx --from agentest-ai==3.10.0 agentest std run \
    --otlp "$demo/profile.otlp.json" --tools "$tmp/tools.json" \
    --ids T5-001 --format json > "$tmp/report.json"
  jq '.results[] | {id, status, detail}' "$tmp/report.json"
  jq -es 'length == 1 and (.[0].results | map([.id, .status])) == [["T5-001", "pass"]]' "$tmp/report.json"
)
```

Expect `pass` and `true`. Change `ambiguous.json` to `clear.json` and repeat.
Then replace `.result` in the extraction line with
`.result | del(.tools[] | select(.name == "get_user_info"))`. With the called
tool missing, expect `fail`, `false` and exit 1.

**Why extract `.result`?** Inspector 2.18.0 and 2.19.0 with
`--method tools/list --format json` wrap the catalog in `result` without
`jsonrpc`. Agentest 3.10.0 accepts the inner object and a
[full JSON-RPC response](https://github.com/srpadmanabhuni/agentest/pull/742).
Passing the Inspector export unchanged gives `n/a` for this trace. The command
can exit zero even for `n/a` or `fail`, so the final jq expression requires an
explicit pass.
