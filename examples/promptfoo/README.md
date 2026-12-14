# Check a Promptfoo chat prompt before running model evaluations

Run LintLang on the same JSON chat file your Promptfoo suite loads. This
example catches a missing retry limit before Promptfoo runs a single
provider call. It then validates the suite and tests that its ticket variable
reaches the rendered prompt using Promptfoo's built-in `echo` provider.

## Try it on the bundled fixture

Use Python 3.10+ and Node 24.15+ in the Node 24 release line. From this
directory in a checkout, install the pinned versions in local environments:

```sh
python3 -m venv .venv
.venv/bin/pip install 'lintlang==0.10.0'
npm install --prefix .promptfoo-tools --no-audit --no-fund 'promptfoo@0.128.0'
export PATH="$PWD/.venv/bin:$PWD/.promptfoo-tools/node_modules/.bin:$PATH"
```

Compare a deliberate regression with the checked-in chat file:

```sh
sed 's/Retry the category lookup at most three times\. Stop after three failed attempts and return the error\./Retry until success./' \
  prompts/support-triage.json | lintlang scan --stdin-filename unbounded-retry.json --fail-on review -
```

```sh
sh check.sh
```

The first command exits 1 and points to line 4 with H2, an unbounded retry.
The second reports `PASS`, validates `promptfooconfig.yaml`, and passes one
rendering case without model credentials. `echo` returns the rendered input.
The assertion checks that the variable was substituted into the user message.
Use a model-backed suite and behavior assertions to check ticket classification
or adherence to the retry limit.

## Run it after prompt changes

Copy `check.sh` and the native config or adapt the three commands in the
script to your repository. In CI, install the same tool versions and invoke
`sh check.sh` from your prompt job. List each repository-owned chat file that
your Promptfoo config references in the LintLang command. Keep those file paths
in sync when adding prompts. Start with `lintlang scan <file>` for advisory
findings, then add `--fail-on review` if you want medium-or-higher findings
to stop the job. The bundled script stops at the first nonzero command.

- `Nothing was inspected` or `ERROR` from LintLang means to check the path and
  use a JSON array of messages with `role` and text `content`. Fix the input
  error before running the suite.
- A failure from `echo` points to the Promptfoo file reference, variables, or
  expected rendered text. Run Promptfoo's config validation from the directory
  containing the config and compare the fixture's `ticket` with the assertion.

LintLang reports static findings in the source JSON. The script covers the
explicit files you name. Inline prompts, generated templates, remote references,
and a model's behavior are outside this example. Use the structural `PASS`,
`REVIEW`, or `FAIL` verdict for gating. LintLang's HERM confidence describes
heuristic coverage of the source and is independent of the Promptfoo result.

The example disables Promptfoo's update checks, output table, result writing,
and sharing. Use synthetic test input with this echo suite. See the
[Promptfoo chat format](https://www.promptfoo.dev/docs/configuration/chat/),
[echo provider](https://www.promptfoo.dev/docs/providers/echo/), and
[telemetry behavior](https://www.promptfoo.dev/docs/configuration/telemetry/).
