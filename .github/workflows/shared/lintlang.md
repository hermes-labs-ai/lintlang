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
  - name: Lint agent instructions with LintLang 0.9.1
    uses: hermes-labs-ai/lintlang@b00b6070226fadfab5919a0646c022aeec787091 # v0.9.1
    with:
      path: ${{ github.aw.import-inputs.path }}
      fail-on: ${{ github.aw.import-inputs.fail-on }}
---
