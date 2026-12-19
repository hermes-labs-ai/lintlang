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

## Where did the itemized charges disappear?

The customer asks for an itemized bill and sees “$10 total.” Did the
billing tool return only the total, or did the reply leave out the $8 plan
and $2 storage charge? Check what came back from the tool before rewriting
its description.

Run [the offline exercise](check_statement.py) from the repository root
with Python 3. It uses five fictional examples and makes no tool or model calls.

```sh
python3 examples/mcp-inspector/check_statement.py
```

| Case | First thing to check |
| --- | --- |
| Directory lookup | Tool choice. The call used `get_user_info` instead of `fetch_user_data`. |
| Total from billing | Tool result. Billing returned only the total. |
| Total in reply | Final answer. The tool supplied both charges. |
| Swapped charges | Final answer. The total still adds up, but the amounts changed places. |
| Itemized reply | Both charges match, even in reverse order. |

The last three cases use the same tool result. The script checks the tool
name, then compares each record with the expected charges in cents. It
prints the first stage to inspect or `match`. Exit 0 means the demo ran.

For your own test, [check the tool names first](https://lintlang.ai/docs/concepts#check-tool-choice-after-a-clean-scan).
This exercise assumes the same member throughout and skips argument checks.
In a real run, verify the member ID locally before comparing the tool result
with the reply. Keep private records out of issue reports.

## When tools arrive on separate pages

The directory and billing tools each pass the description check in isolation.
Put them in the same catalog and H1.6 can compare them. Scanning only the
first page, or scanning each page as a separate file, misses that comparison.

Try the two-page example from the repository root. The helper uses local
fixtures and writes one catalog to standard output. It never calls a tool.

```sh
python3 examples/mcp-inspector/tool_pages.py ambiguous |
  uvx --from lintlang==0.10.0 lintlang scan - --stdin-filename tools.json --fail-on review
```

Expect `REVIEW` with H1.6 and exit 1. Replace `ambiguous` with `clear` for
`PASS` and exit 0. Both runs inspect two tools.

### Use your existing MCP session

Copy [tool_pages.py](tool_pages.py) beside your Python client. Inside its
async function, after initializing one `ClientSession`, collect the list
before writing anything. This adapter was tested with `mcp==2.3.0`.

```python
import json
from tool_pages import from_session

catalog = await from_session(session)
print(json.dumps(catalog, allow_nan=False))
```

Pipe that client's standard output to the same scan command. Keep other
output on standard error. In CI, enable `pipefail` in Bash so a client
failure also fails the job. Keep the catalog local if it contains private
descriptions or schemas.

For a different client, pass an async function to `collect_tools`. It receives
`None` for the first page and the exact cursor for each subsequent request.
Return the decoded `tools/list` **result** with wire keys (`tools` and optional
`nextCursor`). Follow [MCP pagination](https://modelcontextprotocol.io/specification/2025-11-25/server/utilities/pagination)
within one session. Start a separate scan for each server and permission set.

The helper stops on a repeated cursor or tool name, malformed page structure,
an empty overall list or a request for more than 100 pages. If the server
changes its catalog during discovery, restart the traversal. Reaching the end
of a listing cannot establish that the server showed every tool or that an
agent will pick the right one.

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

## When one tool breaks discovery

A client can reject a whole `tools/list` result because one tool declares
`"properties": "not-an-object"`. In the [two-tool sample](../../samples/mcp_invalid_properties.json),
`parcel_status` is valid. The problem is in `list_pickup_points`.

| Local check | First tool alone | Both tools | After replacing the string with `{}` |
| --- | --- | --- | --- |
| TypeScript MCP SDK 1.32.2, `ListToolsResultSchema.safeParse` | Accepted | Rejected at `tools[1].inputSchema.properties` | Accepted |
| Python MCP SDK 2.3.0, `ListToolsResult.model_validate` | Accepted | Accepted | Accepted |

These checks parse a saved result. They do not connect to a server.
[JSON Schema requires an object for `properties`](https://json-schema.org/draft/2020-12/json-schema-core#section-10.3.2.1)
even when a client accepts the list.

The 0.10.0 package on PyPI reports `PASS` on this sample. The source
revision below still prints 0.10.0 but includes the new H3 check. To try it
without changing your installed CLI, run the two blocks separately from
the repository root. You need Git, uv and jq. The first run can download
the pinned source revision and build dependencies.

```sh
uvx --isolated --from git+https://github.com/hermes-labs-ai/lintlang@0e6fa0c5b1f945c0ba7aeb76a468e1184b3a4387 \
  lintlang scan samples/mcp_invalid_properties.json --fail-on fail
```

Expect `FAIL` and exit 1. H3 points to the second tool's `properties` on
line 18. This example takes no named arguments. For a tool that does,
supply a map of names to their schemas instead of discarding them.

```sh
jq '.tools[1].inputSchema.properties = {}' samples/mcp_invalid_properties.json |
  uvx --isolated --from git+https://github.com/hermes-labs-ai/lintlang@0e6fa0c5b1f945c0ba7aeb76a468e1184b3a4387 \
    lintlang scan - --stdin-filename tools.json --fail-on fail
```

Expect `PASS` and exit 0. The original file stays unchanged. For your
own catalog, replace the first command's input with the saved JSON.
H3 checks this shape at the tool input root and inside properties
explicitly typed as objects. It does not validate every JSON Schema
keyword or guarantee that your client will register a tool.

Inspired by [a report about discovery in Nous Research's Hermes Agent](https://github.com/NousResearch/hermes-agent/issues/165758).
The sample is synthetic. We did not reproduce the reported server outage.

## When optional still needs a key

A greeting tool describes `first_name` as “Optional first name”. A customer
skips the name field. Should your client send `{}` or `{"first_name": null}`?

Try the [synthetic tool](nullable.json) from the repository root with
[uv](https://docs.astral.sh/uv/). The first run can download the pinned packages.
Neither command calls a server.

```sh
uvx --from lintlang==0.10.0 lintlang scan examples/mcp-inspector/nullable.json
uv run --no-project --with jsonschema==4.26.0 python examples/mcp-inspector/check_greeting.py
```

LintLang reports PASS. Now look at what the schema validator accepts.

| Arguments | Valid | Why |
| --- | --- | --- |
| `{}` | No | The key appears in `required`. |
| `{"first_name": null}` | Yes | The type allows null. |
| `{"first_name": "Sam"}` | Yes | The type also allows a string. |

A scan of the tool definition cannot tell you which arguments a client will
send. If the server expects the key every time, change the description to
“Always include first_name. Send null when the name is unknown.” Rerun both
commands. All three validation results should stay the same.

If the server accepts omission, remove `first_name` from `required` in a
local copy and run the validator with that file as its last argument.
Now all three inputs should pass. Verify the server contract before changing
a published schema. This exercise checks the schema alone.

## Will copying the defaults break a valid call?

A client sends `{}` to [a fictional shipment tool](shipments.json). That
passes validation. A second client fills in the advertised defaults before
sending the same request. Which argument breaks it?

From the repository root, run the static scan and then try the arguments.
The first run may download the packages. The checks use local files and
never call the tool.

```sh
uvx --from lintlang==0.10.0 lintlang scan examples/mcp-inspector/shipments.json
uv run --no-project --with jsonschema==4.26.0 python examples/mcp-inspector/check_defaults.py examples/mcp-inspector/shipments.json list_shipments
```

The scan reports PASS. The separate [argument check](check_defaults.py)
exits 1. Each default breaks the call on its own.

| Arguments | Result | Reason |
| --- | --- | --- |
| `{}` | Valid | Both keys may be omitted. |
| `{"include_returns":"false"}` | Invalid | The tool expects a boolean. |
| `{"order":"descending"}` | Invalid | The choices are `oldest` and `newest`. |
| Both defaults | Invalid | Both constraints fail. |

In a local copy, change the defaults to `false` without quotes and
`"newest"`. Point the argument check at that copy. All four cases now
pass and it exits 0. Check the intended sort order with the tool owner
before making such a change.

To try another tool, supply a complete saved `tools/list` result, its tool
name and, if needed, `--arguments example.json` with one valid fictional
argument object. Use trusted files. Only omitted top-level properties with
a direct `default` are filled. The script checks each addition separately
and all together against the full Draft 2020-12 input schema. It prints
property names, so review them before sharing. Exit 1 means a tested
combination failed. Exit 2 indicates an input problem or nothing to test.

A [default is an annotation](https://json-schema.org/understanding-json-schema/reference/annotations).
The validator does not insert it. This exercise tests a client's possible
choice. It does not establish what a particular client sends or what the
server does. Use a self-contained schema. External references are unavailable
and format annotations are not enforced.
Omit `nextCursor` in a complete result, as in the page collector above.
For exact arithmetic, the example accepts numbers up to 1,024 characters
with a decimal exponent from −2,048 through 2,048 after accounting for
fractional digits.
