# Catch oversized skill descriptions before release

## What real job this models

A plugin can install successfully and still exceed the 1,024-character
description budget in the Agent Skills specification. The example checks the
decoded frontmatter field before shipping. A YAML block scalar can look short
line by line and exceed the limit as one value. [Agent Skills specification](https://agentskills.io/specification#description-field)

From this example's directory, use Python 3.10 or later with LintLang 0.10.0
installed in your development environment.

```bash
python -m pip install 'lintlang==0.10.0'
lintlang scan fixtures/broken/release-drafter/SKILL.md --patterns H1 --fail-on fail
lintlang scan fixtures/fixed/release-drafter/SKILL.md --patterns H1 --fail-on fail
```

The first scan reports HIGH `H1.7` on `frontmatter.description` and exits 1.
The repair retains the task and trigger in the description. The second scan
exits 0. The [recorded output](expected-output.txt) uses this source
checkout's compact format. LintLang 0.10.0 prints a longer report with
the same finding and exit codes.

To reproduce the recorded format without replacing your installed version,
use [uv](https://docs.astral.sh/uv/) from this example's directory. Repeat
the two scan commands above, replacing the initial `lintlang` in each with
`uvx --quiet --isolated --from ../../.. lintlang`.

### Check every plugin PR

Run this step after checkout and Python setup in your existing validation job.
Replace the paths with the `SKILL.md` files your plugin ships. If packaging
changes the files, scan the staged copies that the release actually installs.

```yaml
- name: Check shipped skill descriptions
  run: |
    python -m pip install 'lintlang==0.10.0'
    lintlang scan \
      skills/release-drafter/SKILL.md \
      skills/changelog-reviewer/SKILL.md \
      --patterns H1 --fail-on fail
```

`--patterns H1` selects description and related metadata checks.
`--fail-on fail` blocks on HIGH or CRITICAL findings and leaves lesser
findings advisory. A missing or unreadable input gives an input error.
Use the file and line in the report to edit the frontmatter, then rerun the
same check. Keep details needed to execute the skill in its body or references.
Keep the project's existing structural, bundle, and host checks alongside this step.

## Provenance

HeyGen's issue reports a load failure on Codex CLI 0.137.0. On a subsequent
HeyGen source revision, the native CI job logged all three length warnings
and finished green. The example uses that revision for its comparison.
[Issue #90](https://github.com/heygen-com/skills/issues/90) · [Native CI run](https://github.com/heygen-com/skills/actions/runs/48164292661)

To repeat the measurement, fetch just the three pinned files. The subshell
removes its disposable copy when the scan exits.

```bash
(
  set -eu
  replay_dir=$(mktemp -d)
  trap 'rm -r -- "$replay_dir"' EXIT
  ref=cbb4f89c91d2adb054706d7a0702557ba864a0f5
  for skill in heygen-avatar heygen-video heygen-translate; do
    mkdir -p "$replay_dir/$skill"
    curl -fsSL "https://raw.githubusercontent.com/heygen-com/skills/$ref/$skill/SKILL.md" \
      -o "$replay_dir/$skill/SKILL.md"
  done
  cd "$replay_dir"
  lintlang scan heygen-{avatar,video,translate}/SKILL.md --patterns H1 --fail-on fail
)
```

LintLang counts the trimmed decoded YAML value.

| Pinned source | LintLang 0.10.0 characters |
| --- | ---: |
| [heygen-avatar/SKILL.md](https://github.com/heygen-com/skills/blob/cbb4f89c91d2adb054706d7a0702557ba864a0f5/heygen-avatar/SKILL.md#L4) | 1,313 |
| [heygen-video/SKILL.md](https://github.com/heygen-com/skills/blob/cbb4f89c91d2adb054706d7a0702557ba864a0f5/heygen-video/SKILL.md#L4) | 1,433 |
| [heygen-translate/SKILL.md](https://github.com/heygen-com/skills/blob/cbb4f89c91d2adb054706d7a0702557ba864a0f5/heygen-translate/SKILL.md#L4) | 1,519 |

The combined scan exited 1 with `H1.7` on each file. Shortening only the
descriptions in disposable copies cleared all three findings and exited 0.
Every other metadata value and the Markdown body of each copy compared
equal before and after. The bundled fixtures were authored for this example.

## What this does not tell you

Loader behavior varies by version. A local `skills/list` check with Codex
CLI 0.162.1 listed all three original and all three shortened skill files.
Use the gate for the portable metadata limit and check discovery and
activation in the host versions you ship for.
