# Check Dify workflow prompts before publishing

LintLang scans the YAML DSL for authored system prompts in Dify Workflow and Chatflow LLM nodes. It also reads completion-model templates. Review findings at their YAML field paths and source locations before you import or publish changes. For a multiline quoted value, the location can point to the start of the field. The scan runs locally without a model or a Dify account.

## Try one scan

From the root of a LintLang checkout containing this guide, run this command with uv installed. Use the checkout because the PyPI 0.10.0 release predates Dify support. [Install uv](https://docs.astral.sh/uv/getting-started/installation/)

```bash
uvx --from . lintlang scan -- samples/dify-order-status.yml
```

The synthetic Order Status workflow reports H2 on `Retry until success.` in the Summarize order node. Rewrite it as `Retry at most three times. If all attempts fail, return an error.` in a working copy and scan again. H2 clears. The sample can be scanned without importing or running the workflow.

## Check an app after each prompt edit

1. Export the draft from the Dify app menu. For an Export DSL download, use the YAML directly. For an Export App download, unpack the `.ifpkg` and use its `app.yaml`. Leave secret values out of the export. [Dify export documentation](https://docs.dify.ai/en/cloud/use-dify/workspace/export-import-apps)
2. Run the scan on the exported YAML. If you already use an authorized `difyctl` session with Service API access, pipe the draft DSL directly to LintLang. `DIFY_APP_ID` identifies your app. Run the following pipeline in Bash or Zsh.

   ```bash
   set -o pipefail
   difyctl export console_app dsl --app-id "$DIFY_APP_ID" \
     | jq -er '.data | select(type == "string" and length > 0)' \
     | uvx --from . lintlang scan --stdin-filename app.yaml -- -
   ```

3. Apply corrections in Studio or in the version-controlled DSL and rerun the scan. Keep advisory output during rollout. In CI, use `--fail-on fail` to block high or critical findings and `--format json` for coverage counts or `--format sarif` for file annotations. Use a pinned Git checkout of LintLang and name the exact export path. A finding in a private prompt can include a short excerpt in the report. [Dify CLI export documentation](https://docs.dify.ai/en/cli/create-and-update-apps-from-dsl-files)

```bash
uvx --from "$LINTLANG_CHECKOUT" lintlang scan --fail-on fail -- dify/order-status.yml
```

If the scan reports nothing inspected, confirm that the YAML is from a Workflow or Chatflow and that an LLM node contains a nonempty system or completion prompt. `inspected.nested_prompts` counts the templates actually scanned. Each template is checked independently. Jinja templates are checked as authored text, with no rendering or variable expansion. Coverage is limited to these LLM fields. Use Dify's own DSL validation and draft execution to check graph wiring, runtime conditions and rendered behavior.
