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
  - name: Lint agent instructions with LintLang 0.10.0
    uses: hermes-labs-ai/lintlang@cdc8a88c1fb212a5384728ab0a2f5e4ca74107c9 # v0.10.0
    with:
      path: ${{ github.aw.import-inputs.path }}
      fail-on: ${{ github.aw.import-inputs.fail-on }}
---
