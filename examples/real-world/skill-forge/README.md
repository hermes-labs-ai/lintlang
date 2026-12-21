# Skill Forge's LintLang check

The BMAD Skill Forge maintainer reported **271 PASS, 10 REVIEW, and 0 FAIL** after a punctuation sweep described as covering 222 files under `skills/`. The hosted LintLang job showed the same result, plus 149 SKIPPED. The job scans the whole `skills/` tree. It inspected 281 of 430 inputs. The final pull request diff had 221 changed paths under `skills/` and 237 changed paths across the repository. [Maintainer report](https://github.com/armelhbobdad/bmad-module-skill-forge/pull/1356) · [Hosted check](https://github.com/armelhbobdad/bmad-module-skill-forge/actions/runs/49561692039/job/152602848792).

## Reproduce the result

With Git, Bash, Node and npm, uv, Python 3.12 (managed by uv if needed), and jq available, run the replay from this directory. The script fetches the two public Git revisions and the pinned LintLang package. It runs Skill Forge's actual `npm run lint:instructions` at the [base](https://github.com/armelhbobdad/bmad-module-skill-forge/tree/8ecfbad2b18dcece49c66f7bf53f87fa1e4e991b) and [PR head](https://github.com/armelhbobdad/bmad-module-skill-forge/tree/4dc5ddff1c969c7145d26427d9ec165fb1a85398), then verifies the verdict counts and compares medium findings by path, rule, and matched assignment.

```bash
bash replay.sh
```

Both snapshots produced the same counts and the same 11 medium findings. The replay prints all 11 with their paths and matched assignments. The hosted job used GitHub's pull-request merge ref. [Skill Forge workflow](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/4dc5ddff1c969c7145d26427d9ec165fb1a85398/.github/workflows/quality.yaml#L105-L130) · [Package script](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/4dc5ddff1c969c7145d26427d9ec165fb1a85398/package.json).

## Interpret the ten reviews

REVIEW counts **files**. All ten were Python files with medium P1 (Uncalibrated Threshold) findings. Nine files had one each. `aggregate-coherence.py` had two, one for each weight in its 0.6/0.4 split. Its comment explains what the weights combine. For triage, check whether a value is an intentional policy default or an empirically tuned boundary, and look for its rationale and tests before changing it. For example, `skf-detect-docs.py` explains how it uses the 0.7 link ratio to identify a navigation hub. Decide whether the boundary needs a rationale or calibration evidence. [Coherence weights](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/4dc5ddff1c969c7145d26427d9ec165fb1a85398/skills/skf-test-skill/scripts/aggregate-coherence.py#L172-L175) · [Link-ratio threshold](https://github.com/armelhbobdad/bmad-module-skill-forge/blob/4dc5ddff1c969c7145d26427d9ec165fb1a85398/skills/bmod-skf/scripts/skf-detect-docs.py#L1828-L1832).

`--fail-on fail` keeps these medium findings visible with exit 0. High or critical findings and input errors fail the check. `--fail-on review` would also block on the same ten files. SKIPPED means LintLang found no supported content to inspect in that input. Check the inspection scope if you expected any skipped files to be covered. [LintLang verdict and input error reference](https://github.com/hermes-labs-ai/lintlang/blob/v0.10.0/docs/github.md#findings-thresholds-and-input-errors).

## Adopt the check

Copy [lintlang.yml](lintlang.yml) to `.github/workflows/lintlang.yml` in your repository. Set `skills` to the directory that holds the instructions you ship. This job runs the same scanner command as Skill Forge directly, so it needs no Node dependencies. It uses Python 3.12 and the historical LintLang 0.10.0 pin. The isolated uv invocation lets the scan run independently of installed uv tools. [Skill Forge's pin and isolation change](https://github.com/armelhbobdad/bmad-module-skill-forge/pull/1331).

Run the same check locally, or add `--format json` and list each medium finding's path and line for review.

```bash
uvx --python 3.12 --isolated lintlang@0.10.0 scan skills --fail-on fail
uvx --python 3.12 --isolated lintlang@0.10.0 scan skills --fail-on fail --format json > lintlang.json
jq -r '.[] | .file as $file |
  .structural_findings[] | select(.severity == "medium") |
  [$file, .line, .code, .evidence] | @tsv' lintlang.json
```

Check that the first PR run inspected the intended files and that a known failing fixture makes it exit 1. Then require the `lintlang` check in your branch rules if it belongs in your merge policy.
