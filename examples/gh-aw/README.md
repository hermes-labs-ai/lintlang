# Lint agent instructions before an agentic workflow runs

Import the shared LintLang component into a
[GitHub Agentic Workflow](https://github.github.com/gh-aw/reference/imports/)
to scan the checked-out repository before the agent starts. The component
uses the released LintLang 0.10.0 Action at an exact commit. The scan is
local and deterministic; it makes no model calls. Installing the Action's
Python dependencies requires package-network access.

Add this to your workflow's existing frontmatter:

```yaml
imports:
  - uses: hermes-labs-ai/lintlang/.github/workflows/shared/lintlang.md@4001a68993564612e7a45c1687d27c571ec5ac94
    with:
      path: AGENTS.md
      fail-on: fail
```

Run `gh aw compile <your-workflow>`. If safe update mode flags the new
Action, review the generated `uses:` line against the
[pinned component](https://github.com/hermes-labs-ai/lintlang/blob/4001a68993564612e7a45c1687d27c571ec5ac94/.github/workflows/shared/lintlang.md)
and follow your repository's approval process.
Commit the generated `.lock.yml` and
`.github/aw/imports/` cache together with the workflow. gh-aw records the
resolved import commit; review the generated permissions and steps before
running your workflow. This component adds a pre-execution Action step. It
does not add tools, safe outputs, write permissions, triggers or an AI engine.
Your workflow still owns its engine, checkout and network policy.

`path` defaults to `AGENTS.md`. Choose an existing supported instruction file,
tool definition or directory. The component does not execute scanned content.
The Action needs a checked-out repository; keep gh-aw's normal checkout
behavior enabled.

`fail-on` defaults to an empty string: findings remain advisory. Set `fail` to
stop before agent execution on a `FAIL` verdict, or `review` to stop on either
`FAIL` or `REVIEW`. Input errors fail even in advisory mode. A clean verdict
covers recognized static checks only; it does not establish runtime safety.
See the [Action guide](../../docs/github.md) for its input and error
contracts.

For deterministic local checks, run the same released CLI without launching
an agent:

```sh
python3 -m venv .venv-lintlang
.venv-lintlang/bin/python -m pip install 'lintlang==0.10.0'
.venv-lintlang/bin/lintlang scan AGENTS.md --fail-on fail
```

Compiling a workflow and executing this scanner locally do not prove a hosted
agent run or independent adoption. Running the surrounding agentic workflow
may consume the caller's AI credits.
