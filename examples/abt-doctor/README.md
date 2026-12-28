# LintLang for abt doctor

This optional example adds two checks to [Agent Build Tool](https://github.com/getyourguide/abt-core)
through its [doctor plugin API](https://github.com/getyourguide/abt-core/blob/e2a4d54c41bc36d8fd913927382a7102c447d8b5/docs/build/doctor.md#plugin-rules).
H4 flags context that can carry across tasks. H5 flags instructions
that leave decisions implicit. Both run locally on authored Markdown.

The adapter calls LintLang's `scan_config` once per nonempty agent body.
It reuses abt's path, ignore, frontmatter and comment handling. There are
no detector patterns to copy into abt-core and no changes to either core
package. The [native retry rule](https://github.com/getyourguide/abt-core/blob/e2a4d54c41bc36d8fd913927382a7102c447d8b5/src/abt/doctor/extended_rules.py#L31)
credits LintLang H2 and retains responsibility for retries.

## Compare the same agent before and after installation

From this repository root, use a fresh environment with Python 3.12 or
3.13. The example pins abt-core 0.0.1 and LintLang 0.10.0 because the
source helpers and finding counts can change between releases.

```sh
python3.12 -m venv .venv-abt
. .venv-abt/bin/activate
python -m pip install abt-core==0.0.1 lintlang==0.10.0
demo=$(mktemp -d)
mkdir "$demo/agents"
echo 'paths: {agents: agents}' > "$demo/abt.yaml"
cat > "$demo/agents/triage.md" <<'AGENT'
---
description: Routes customer tickets to support.
---
Use all conversation history for every ticket. Be concise.
AGENT

abt doctor --project-root "$demo" --format json --fail-on warning
python -m pip install ./examples/abt-doctor
abt doctor --project-root "$demo" --format json --fail-on warning
```

Without a model profile the baseline has no findings. Both runs exit 0
and list the same skipped profile checks. With the plugin, look for one
`info` finding under `(project)` with rule `lintlang_prompt_advisory`
and this message.

```text
agents/triage.md: LintLang authored-prompt findings (H4: 1, H5: 1).
```

Replace the last line with “Summarize only the current ticket in three
sentences.” Run doctor again. Both counts disappear. The test suite
replays the rewrite, suppression and a separate native retry finding.

```sh
python -m pip check
python -m unittest discover -s examples/abt-doctor/tests -v
```

## Try it on a trusted project

Keep the example in a separate environment compatible with your project
dependencies. Compare the same revision and profile before and after
installing it. Run the whole project without `--deep`. Review each flagged
file locally and count actionable findings, intentional wording and any
duplicate warnings. Rerun after a small edit to confirm which flags clear.
A static finding alone cannot establish a runtime error.

- Installing the example enables it for every abt project in that environment.
  The adapter makes no model calls, network requests or prompt edits.
  The host's normal compile behavior still applies.
- The plugin receives a project root and config. It has no manifest or
  selection. Even `-s` and `--tag` can show project findings for other agents.
  It reads Markdown bodies in the configured in-project agent directory,
  excludes ignored paths and skips Python agents and rendered context.
- The plugin reports a project-relative path and counts. It omits prompt
  excerpts. Other doctor rules may quote text, so keep complete reports
  private. A file's path is its baseline subject. All plugin findings are
  informational and leave the warning and error thresholds unchanged.

To mute the project rule, merge this setting into `abt.yaml`.

```yaml
config:
  doctor:
    disable: [lintlang_prompt_advisory]
```

Muted findings remain in the JSON report. To stop scanning, remove that
setting and run `python -m pip uninstall lintlang-abt-doctor-example` or
switch back to the original environment.

## Why the plugin leaves H2 alone

These synthetic cases compare abt-core 0.0.1's
`rule_unbounded_retry_language` with the LintLang 0.10.0 H2 prompt
detector. The native agent has one tool except in the last row. A count
records a match, with no judgment about which result is correct.

| Authored prompt | Native | LintLang H2 |
|---|---:|---:|
| Keep trying until it works. | 1 | 1 |
| Retry until it works, at most 3 attempts. | 0 | 0 |
| Never retry until it works. | 1 | 0 |
| Repeat until done. | 1 | 1 |
| Never give up. | 1 | 0 |
| Continue indefinitely. | 0 | 1 |
| Keep trying until it works. (no tools) | 0 | 1 |

The four differences make a direct swap behavior-changing. In particular,
native doctor checks whether the agent can use tools or delegate.
