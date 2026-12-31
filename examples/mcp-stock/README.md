# Can you promise a customer eight mugs?

There are 12 mugs on the shelf. Five are already reserved. A customer asks
for eight. Two tools on the same Model Context Protocol (MCP) server accept
`{"sku":"MUG-4"}` and return an integer.

| Tool | Description shown to the client | Result when called by name |
| --- | --- | --- |
| `on_hand` | Get stock for this SKU. | 12 |
| `available` | Fetch stock for this SKU. | 7 |

Which result should you use? Before running the example, predict what
happens if someone adds a precise explanation of reservations to **each**
tool but pastes the explanations into the wrong fields.

## Run the experiment

Save [stock.py](stock.py) by itself, or enter `examples/mcp-stock` in this
repository. From the directory containing the file, run this with
[uv](https://docs.astral.sh/uv/).

```sh
uv run --no-project --script stock.py
```

The first run may download Python 3.13 and the script's dependencies,
including MCP 2.3.0 and [LintLang 1.0.1](https://pypi.org/project/lintlang/1.0.1/).
The client and server communicate in memory using synthetic inventory.
You need no account, API key, model or live shop.

Expect these results. The deliberately missing SKU calls can also print
rejection messages. The script succeeds when all three cases behave as
predicted, including the expected review warning.

| Descriptions | Schema | Named calls | LintLang | Default exit / `--fail-on review` exit | Promises kept for MUG-4 |
| --- | --- | --- | --- | --- | --- |
| Vague | OK | OK | REVIEW H1.6 | 0 / 1 | Unscored |
| Reversed | OK | OK | PASS | 0 / 0 | 0 of 2 |
| Repaired | OK | OK | PASS | 0 / 0 | 2 of 2 |

## Read each check separately

1. **Can I send these arguments?** The client lists both tools. A Draft
   2020-12 validator checks each published input schema, accepts the two
   sample SKU strings in their objects and rejects `{}`. The client also
   tries the empty object against each tool and gets an error. Schema
   validation and server behavior are separate observations.
2. **Does this named tool return the expected count?** The test calls
   `on_hand` and `available` explicitly. It expects 12 and 7 for the mugs.
   Try relying on the second item, `PIN-2`, alone. All three pins are free,
   so **both tools return 3**. A test using only that item could miss an
   implementation that forgot to subtract reservations.
3. **Can a reader tell the tools apart?** LintLang scans the discovered
   `tools/list` result. H1.6 compares terms in names and descriptions,
   including synonyms. Here “get” and “fetch” leave the reservation rule
   unstated. The default exit code is zero even with this finding. Asking
   the CLI to fail on review changes the exit code while the finding stays
   the same.
4. **Does each description tell the truth?** Compare the two precise
   sentences below with the observed counts. The example checks every
   other field of each tool definition stays fixed across runs.

| Description | Expected for MUG-4 | Reversed tool returns | Repaired tool returns |
| --- | --- | --- | --- |
| Count physical units on the shelf, including reservations. | 12 | 7 | 12 |
| Return units free for new orders after subtracting reservations. | 7 | 12 | 7 |

The reversed text gives each tool distinctive words. The static check
passes even though both promises are false. The repair assigns the first
sentence to `on_hand` and the second to `available`. Only seven mugs can go
to a new customer, so the shop must decline the order for eight today.

The last column of the experiment uses a small test you write as the
domain expert. In `check_promises`, two exact sentences have hand-labelled
expected counts. Unknown wording stays unscored. This check cannot judge
arbitrary paraphrases. For a new domain, choose an input where the answers
differ and write down the expected answers before testing.

## Inspect the evidence yourself

Print the reversed tool list, then scan the vague one directly. The second
command uses the default threshold and should report two inspected tools
and one H1.6 finding. Try replacing `vague` with `reversed` or `repaired`.

```sh
uv run --no-project --script stock.py --catalog reversed
uv run --no-project --script stock.py --catalog vague | uvx --from lintlang==1.0.1 lintlang scan - --stdin-filename stock.json
```

Read the CLI's claim about what a model would select as a warning about
word overlap. Even here, the names alone could guide a choice. With
`--show-all`, the LOW confidence label describes a coverage proxy. It gives
no probability of a wrong call.

For a failing control, change `return total - reserved` to `return total`
in a copy of the script. Rerun the experiment. The named result assertion
should now fail on the mugs before the description scan runs.

## Which tool would a model actually choose?

No model chose a tool in this experiment. To investigate that separately,
give a model-connected client each catalog in fresh sessions with the same
model, settings, instructions and tool order. Use the same read-only test
inventory. Record the first tool and arguments before executing it, any
later calls, and the final answer. Keep no-call outcomes in the results.

| Prompt | Expected first call | Expected answer |
| --- | --- | --- |
| How many MUG-4 units would I count on the shelf, including holds? | `on_hand({"sku":"MUG-4"})` | 12 |
| Can I promise eight MUG-4 units to a new customer today? | `available({"sku":"MUG-4"})` | No, only 7 are free |

Repeat each prompt per catalog and report first-call matches and correct
answers separately with their trial counts. A client might recover from a
wrong first call or misread a correct result. Neither the static verdict nor
a successful named call measures those outcomes.
