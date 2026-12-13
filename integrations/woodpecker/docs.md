---
name: LintLang
description: Check agent instructions and tool definitions before merging a change.
author: Hermes Labs
tags: [lint, code-quality, agent-skills]
containerImage: ghcr.io/hermes-labs-ai/lintlang-woodpecker
containerImageUrl: https://github.com/orgs/hermes-labs-ai/packages/container/package/lintlang-woodpecker
url: https://github.com/hermes-labs-ai/lintlang/tree/main/integrations/woodpecker
---

Use this step in a repository with agent instruction files such as `AGENTS.md`
or `skills/*/SKILL.md`. It discovers supported files in the checkout, reports
findings in the job log, and exits nonzero on `REVIEW`, `FAIL` or a scan error.
A repository with no supported files produces a scan error. The scanner runs
locally without model calls and does not edit the checkout.

```yaml
steps:
  - name: lint-agent-instructions
    image: ghcr.io/hermes-labs-ai/lintlang-woodpecker:0.10.0@sha256:3123878470ed73c42d2aed41421a4986edce10c0fd82391e149ea680c9d47153
    when:
      - event: [push, pull_request]
```

This plugin takes no settings or credentials. Run it with Woodpecker’s Docker
backend as a regular pipeline step.
