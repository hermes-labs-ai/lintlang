# Check Dify workflow prompts before publishing

LintLang scans the YAML DSL for authored system prompts in Dify Workflow and Chatflow LLM nodes. It also reads completion-model templates. Review findings at their YAML field paths and source locations before you import or publish changes. For a multiline quoted value, the location can point to the start of the field. The scan runs locally without a model or a Dify account.

## Try one scan

With Git and uv installed, run these commands in an empty scratch directory. `uvx` fetches and caches LintLang from a pinned Git commit, so you can run the scan from any project. The PyPI 0.10.0 release predates Dify support. [Install uv](https://docs.astral.sh/uv/getting-started/installation/)

```bash
curl -fsSL -o dify-order-status.yml \
  https://raw.githubusercontent.com/hermes-labs-ai/lintlang/13748473c5ad6bdb93daf9f432149d61740d2201/samples/dify-order-status.yml
uvx --from 'git+https://github.com/hermes-labs-ai/lintlang.git@13748473c5ad6bdb93daf9f432149d61740d2201' \
  lintlang scan -- dify-order-status.yml
```

The synthetic Order Status workflow reports H2 on `Retry until success.` in the Summarize order node. Rewrite it as `Retry at most three times. If all attempts fail, return an error.` in a working copy and scan again. H2 clears. The sample can be scanned without importing or running the workflow.

## Check an app after each prompt edit

Export the draft from the Dify app menu. For an Export DSL download, use the YAML directly. For an Export App download, unpack the `.ifpkg` and use its `app.yaml`. Leave secret values out of the export. [Dify export documentation](https://docs.dify.ai/en/cloud/use-dify/workspace/export-import-apps)

Run this from your own project locally or in CI. Replace the quoted path with the exported file. Apply corrections in Studio or in the version-controlled DSL, then scan the updated export again.

```bash
uvx --from 'git+https://github.com/hermes-labs-ai/lintlang.git@13748473c5ad6bdb93daf9f432149d61740d2201' \
  lintlang scan --fail-on fail -- 'dify/Order Status.yml'
```

Omit `--fail-on fail` for advisory review. Use `--format json` for coverage counts or `--format sarif` for file annotations. A finding in a private prompt can include a short excerpt in the report.

### Stream an export from difyctl

If you already use `difyctl` with Service API access, set `DIFY_APP_ID` to your app ID and run this pipeline in Bash or Zsh with `jq` installed. [Dify CLI export documentation](https://docs.dify.ai/en/cli/create-and-update-apps-from-dsl-files)

```bash
set -o pipefail
difyctl export console_app dsl --app-id "$DIFY_APP_ID" \
  | jq -er '.data | select(type == "string" and length > 0)' \
  | uvx --from 'git+https://github.com/hermes-labs-ai/lintlang.git@13748473c5ad6bdb93daf9f432149d61740d2201' \
      lintlang scan --stdin-filename app.yaml -- -
```

If the scan reports nothing inspected, confirm that the YAML is from a Workflow or Chatflow and that an LLM node contains a nonempty system or completion prompt. `inspected.nested_prompts` counts the templates actually scanned. Each template is checked independently. Jinja templates are checked as authored text, with no rendering or variable expansion. Coverage is limited to these LLM fields. Use Dify's own DSL validation and draft execution to check graph wiring, runtime conditions and rendered behavior.

### Upgrade the scanner pin

To upgrade, replace the Git commit with a verified newer commit, or use `uvx lintlang@VERSION` once a published release includes Dify support. Before updating CI, run the original sample and its corrected copy with `--fail-on fail`. Check that the original exits `1`, the corrected copy exits `0`, and each still reports one inspected prompt.
