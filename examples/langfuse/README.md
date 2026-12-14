# Review Langfuse prompts before promotion

Run LintLang on the literal instructions stored in a Langfuse candidate
version. The review can flag structural issues such as an unbounded retry
before you run a model eval or move a deployment label. It reads a local JSON
file and reports the prompt name, version, instruction block, line, and rule
code. Prompt text stays out of the report.

## Try the examples

In a Python 3.10 or later virtual environment, install the verified scanner
version and run the sample from the LintLang repository root.

```sh
python -m pip install 'lintlang==0.10.0'
python examples/langfuse/review_export.py examples/langfuse/fixtures/staging-export.json
```

The synthetic bulk export contains text and chat prompts. Expect three reviewed
blocks and one critical H2 at line 2 of the first chat message in
`support/refund` version 4. The advisory run exits 0. The user message contains
the same unbounded retry wording and appears as skipped, so it adds no finding.
Use `python -m lintlang patterns` to look up a reported rule.

Enable a gate on the candidate, then recheck the corrected version as it would
appear in the Git sync file.

```sh
python examples/langfuse/review_export.py examples/langfuse/fixtures/staging-export.json \
  --name support/refund --version 4 --fail-on review
# Exits 1 with H2.
python examples/langfuse/review_export.py examples/langfuse/fixtures/langfuse_prompt.json \
  --name support/refund --version 5 --fail-on review
# Both instruction messages pass, and the command exits 0.
```

## Use with your Langfuse project

On the staging project’s **Prompts** page, choose **Export** and save the JSON
file. Check the candidate’s name and version in the UI and supply those values
as `--name` and `--version`. Choose **All versions** if the candidate is older
than the latest version.

For recurring review, run the same script over `langfuse_prompt.json` after
each candidate commit from your [Langfuse Git sync workflow](https://langfuse.com/docs/prompt-management/features/github-integration#sync-langfuse-prompts-to-a-repository).
Configure that sync to include staging versions so review can happen before
promotion. The [example GitHub Actions workflow](github-review.yml) runs on pull
requests and pushes that change the synced file, and can be run manually.
Copy `review_export.py` to `scripts/` and `github-review.yml` to
`.github/workflows/`. Keep repositories holding private prompt text private.

Start with the advisory command if you need to triage existing findings.
`--fail-on review` exits 1 for medium or higher findings.
`--fail-on fail` exits 1 for high or critical findings.
A malformed input, missing scanner, or selection with no reviewable
instructions exits 2. When either gate is enabled, every selected version must
have reviewable instructions. An export containing a placeholder-only version
can be inspected in advisory mode alongside versions with literal instructions.
For a version that cannot be found, confirm the selected project, version, and
export mode.

Keep the model evaluation and label change in your existing Langfuse workflow.
If your branch receives direct sync commits, use their review run when deciding
whether to promote that exact version.

## Coverage

- Each text prompt and each `system` or `developer` chat message is passed to
  LintLang's text parser as a separate input. Other roles and message
  placeholders are listed as skipped.
- Template variables and references stay unresolved. A block containing only
  those tags is skipped. Review referenced prompts separately and use Langfuse
  Prompt Experiments to evaluate the assembled prompt with representative inputs.
  Config, tags, deployment labels, and comparisons between messages are outside
  this check’s scope.
- The adapter accepts a bulk export array and the single prompt object written
  by the published Git sync example. A raw webhook or repository dispatch event
  wraps that object. Save its `prompt` object before scanning it.

Synthetic fixtures follow [Langfuse v4.98.0’s export handler](https://github.com/langfuse/langfuse/blob/v4.98.0/web/src/features/prompts/server/routers/promptRouter.ts#L1564-L1618),
[chat message schema](https://github.com/langfuse/langfuse/blob/v4.98.0/packages/shared/src/server/llm/types.ts#L196-L242),
and the [Git sync payload](https://langfuse.com/docs/prompt-management/features/github-integration#sample-webhook-payload).
