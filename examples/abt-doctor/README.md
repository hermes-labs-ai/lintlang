# LintLang for abt doctor (experimental example)

[Agent Build Tool (abt)](https://github.com/getyourguide/abt-core) already has a
native `unbounded_retry_language` doctor rule that attributes H2 to LintLang.
This independently installable example uses abt's documented
`abt.doctor_rules` entry-point group to add two complementary, deterministic
authored-prompt checks. It adds no mandatory dependency to either core package.

- H4: context boundary erosion.
- H5: implicit instruction failure.

The existing H2 rule, its severity, selection semantics, suppression ID and
output are **unchanged**. This example does not run H2 a second time. A small
comparison found different results for negated retry language, indefinite
continuation and agents without tools, so replacing abt's H2 with LintLang
would not be behavior-preserving.

## Try it (in an isolated environment)

The reviewed source revisions were abt-core
`e2a4d54c41bc36d8fd913927382a7102c447d8b5` and LintLang
`33a7e5f8f4ad848f2f5c411da51a45d872e7d9c1`. abt is alpha; the
example's dependency ranges are provisional, not a tested release matrix.

From a checkout of LintLang containing this example, with Python 3.12+:

```sh
python -m venv .venv-abt
source .venv-abt/bin/activate
python -m pip install "abt-core @ git+https://github.com/getyourguide/abt-core.git@e2a4d54c41bc36d8fd913927382a7102c447d8b5"
python -m pip install "lintlang @ git+https://github.com/hermes-labs-ai/lintlang.git@33a7e5f8f4ad848f2f5c411da51a45d872e7d9c1"
python -m pip install ./examples/abt-doctor
python -m unittest discover -s examples/abt-doctor/tests -v
```

Make a temporary project with `abt.yaml` containing `paths: {agents: agents}`.
Create `agents/summary.md`:

```markdown
---
description: Summarizes reports for readers.
---
Be concise. Summarize the report.
```

Run the normal doctor command from the project directory (no model or key is
needed for static checks):

```sh
abt doctor --project-root . --format json
```

The intended additional finding, as observed through the native model in the
isolated source-level test, is:

```json
{
  "agent": "(project)",
  "rule": "lintlang_prompt_advisory",
  "severity": "info",
  "subject": "agents/summary.md",
  "message": "agents/summary.md: LintLang authored-prompt findings (H5: 1)."
}
```

Changing the body to `Summarize the report in three sentences.` removes the
plugin finding. Doctor's built-in findings remain as before. For JSON/CLI
verification, inspect the normal report before and after the change; this
repository's current run could not install abt's full runtime dependency set.

## Scope and opt-out

Installing this separately named example package opts in for abt projects in
that environment. It runs once per project, **not** once per selected agent.
It uses abt's project path resolver, ignore filter and Markdown frontmatter
and comment helpers. It inspects authored Markdown bodies under the
configured in-project agent directory, not Python agents, generated context,
frontmatter, profiles, rendered prompts or unrelated project files. It does
not follow sources outside the project. It does not inspect the compiled
manifest or reproduce `-s` / `--tag` selection; findings are project-level
even when doctor is run selectively. It is not an exhaustive review of
what a model actually receives.

The adapter reports counts with the relative source path (not raw prompt
text) and leaves warnings/errors and exit thresholds untouched: all adapter
findings are `info`. The source file subject separates baseline identities.
Use the matching LintLang scan on the authored text when reviewing a
finding. No model calls, network requests, prompt rewrites, or runtime
changes occur in the adapter.

To silence the plugin, add to `abt.yaml`:

```yaml
config:
  doctor:
    disable: [lintlang_prompt_advisory]
```

Or uninstall the example package. A passing report is static evidence only.

## Validation status

The example wheel and seven focused tests passed in a **partial source-level
harness**: real pinned LintLang source, upstream doctor models, entry-point
discovery, path/ignore/frontmatter helpers, and explicit stand-ins for
unavailable dependency edges. No full abt installation, CLI execution,
upstream CI, release compatibility matrix, or production validation has
been completed. The tests above are written for the actual package; run them
in a normal dependency-enabled environment before promoting this example.

### H2 behavior characterization

The following synthetic fixture comparison executed the exact native
`rule_unbounded_retry_language` function and constants from the pinned
source in isolation, and LintLang's actual H2 detector. Counts are findings,
not an accuracy benchmark. The last case intentionally has no tools; the
others have one.

| Authored prompt | Native | LintLang H2 |
|---|---:|---:|
| Keep trying until it works. | 1 | 1 |
| Retry until it works, at most 3 attempts. | 0 | 0 |
| Never retry until it works. | 1 | 0 |
| Repeat until done. | 1 | 1 |
| Never give up. | 1 | 0 |
| Continue indefinitely. | 0 | 1 |
| Keep trying until it works. (no tools) | 0 | 1 |

A future replacement should be evaluated with abt maintainers against a
shared compatibility corpus and a manifest-aware boundary; not silently
substituted through the project-level plugin hook.
