---
import-schema:
  path:
    type: string
    default: AGENTS.md
  fail-on:
    type: choice
    options: ["", fail, review]
    default: ""
steps:
  - name: Lint agent instructions with LintLang 0.9.0
    uses: hermes-labs-ai/lintlang@8c624b1cc71d99b57efc92148ac8d3e05209e45c # v0.9.0
    with:
      path: ${{ github.aw.import-inputs.path }}
      fail-on: ${{ github.aw.import-inputs.fail-on }}
---
