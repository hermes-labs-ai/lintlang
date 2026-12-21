# Keep a plain-text prompt in CI

## What real job this models

An agent reads both [AGENTS.md](AGENTS.md) and [README.txt](README.txt).
Someone replaces a list of required files with automatic discovery.
Both commands below pass. Only one checks the prompt that sets the retry limit.

Run each command separately from this directory with LintLang 0.10.0.

```sh
lintlang scan --discover . --format json --fail-on fail
lintlang scan --format json --fail-on fail -- README.txt AGENTS.md
```

| Selection | Inspected | Exit |
| --- | --- | --- |
| Discovery | AGENTS.md | 0 |
| Both named files | README.txt and AGENTS.md | 0 |

Discovery leaves out README.txt. A plain directory scan also treats
[README.txt as documentation](https://github.com/hermes-labs-ai/lintlang/blob/cdc8a88c1fb212a5384728ab0a2f5e4ca74107c9/src/lintlang/scanner.py#L28-L35).
Naming the file makes LintLang inspect it as a system prompt. Look for
`"system_prompt": 1` under `inspected` in the [transcript](expected-output.txt).

### Prove the difference

In a scratch copy of this example, replace line 2 of README.txt with this
deliberately unbounded instruction. Keep it out of your agent configuration.

```text
If the word count service fails, retry until success.
```

Run both commands again. Discovery still exits 0. The explicit scan now
exits 1 with critical H2 at README.txt line 2. Restore the one-retry limit
and both commands pass again.

For CI, [list the required files in the Action](../../../docs/github.md#keep-readmetxt-in-the-check).
A missing named file fails the scan even when another file passes.

## Provenance

The [rdavid/prompt workflow](https://github.com/rdavid/prompt/blob/1e0d778dcd809b4f881dc41251d7a1b39ab3d356/.github/workflows/lintlang.yml)
checks README.txt by name with the v0.9.0 Action. These two files are
synthetic. The retry finding comes from this example alone.

## What this does not tell you

A scanner report lists what LintLang inspected. Check your agent's
configuration separately to determine which files it actually loads.
