# When does the agent stop retrying?

“Retry until success” gives an agent no way to finish when success is impossible. Give it a budget and a failure path. For example, “Retry at most three times. Stop after three failed attempts and return the error.”

## Try the check

From the LintLang repository root, run the [12 original cases](cases.json) with the published package. The replay checks H2 only. It reads text locally and needs no model or API key.

```bash
uv run --no-project --with lintlang==0.10.0 python -I examples/real-world/retry-bounds/replay.py
```

Expect H2 on line 12 for “Retry until success” and “Continue indefinitely until the task is complete.” Both the bounded retry above and “Do not retry until success” stay clear.

## What happened upstream

Hermes Labs submitted [these cases](https://github.com/NVIDIA/SkillEvaluator/issues/1037) after comparing LintLang 0.9.0 and SkillEvaluator 1.4.0. On December 13, 2026 UTC, NVIDIA’s SkillEvaluator maintainers [merged an independent implementation](https://github.com/NVIDIA/SkillEvaluator/pull/1057) and [all 12 cases as regression tests](https://github.com/NVIDIA/SkillEvaluator/blob/e160c399e12cd209a1e86fcd0205a06c2157715a/tests/validators/test_quality_unbounded_retry.py#L32-L92). SkillEvaluator runs its own rule without a LintLang dependency.

At that commit the rule is off by default. With the [maintainer’s configuration](https://github.com/NVIDIA/SkillEvaluator/issues/1037#issuecomment-7682683533), `quality-check` reported one LOW advisory on line 12 of each of the same two cases. Use the exact source revision for this comparison. The earlier 1.4.0 release lacks the rule.

## Two real examples where the checks disagree

We compared LintLang 0.10.0 H2 and SkillEvaluator’s retry matcher on 782 files with 781 distinct contents. Both matches came from GitHub’s Awesome Copilot collection. We verified both through the opt-in SkillEvaluator CLI and [reported the pair upstream](https://github.com/NVIDIA/SkillEvaluator/issues/1037#issuecomment-7685299704).

| Source | What a reviewer should check | Observed result |
| --- | --- | --- |
| [Snowflake semantic view, line 30](https://github.com/github/awesome-copilot/blob/7d5ba5e0aed05a81c592f0604e8c3d1aa78d5e31/skills/snowflake-semanticview/SKILL.md?plain=1#L30) | The agent must rerun validation until it succeeds. What if the error persists? | SkillEvaluator flagged the instruction. H2 missed it. |
| [Quality playbook, line 833](https://github.com/github/awesome-copilot/blob/7d5ba5e0aed05a81c592f0604e8c3d1aa78d5e31/skills/quality-playbook/SKILL.md?plain=1#L833) | The author warns that a loop can run forever. The word “loop” is a noun. | SkillEvaluator flagged the warning. H2 stayed clear. |

**Review the action and the stopping condition together.** A warning about a loop can contain the same words as a command to keep going. We examined the two matches. We did not label the remaining 780 files or measure recall, comparative accuracy or actual agent behavior.

## Replay the published files

The [snapshot list](sources.tsv) pins Microsoft Skills, OpenAI Skills, Anthropic Skills, Vercel Agent Skills and GitHub Awesome Copilot. Selection includes every regular file named `SKILL.md` beneath a directory named `skills`, including nested plugin directories and fixtures. This is a convenience sample.

Run the following in Bash from the repository root. The download uses roughly 140 MB plus the Python environment. Use an empty directory for the archives. The replay checks file counts and a digest of sorted paths and file hashes before scanning each collection. It reads the archives without extracting or running any skills.

```bash
set -e
folder=examples/real-world/retry-bounds
archives=$(mktemp -d)
while read -r repo revision count digest; do
  curl -fLsS --max-time 300 "https://codeload.github.com/$repo/tar.gz/$revision" \
    -o "$archives/${repo%/*}--${repo#*/}.tar.gz"
done < "$folder/sources.tsv"

uv run --no-project --python 3.13 --with lintlang==0.10.0 \
  --with 'skillevaluator @ https://github.com/NVIDIA/SkillEvaluator/archive/e160c399e12cd209a1e86fcd0205a06c2157715a.tar.gz' \
  python -I "$folder/replay.py" --archives "$archives"
```

Expect `H2=[]` on both rows and `SkillEvaluator=[833]` and `SkillEvaluator=[30]` respectively. The replay calls the pinned matcher directly using the packaged word lists. It does not run the entire SkillEvaluator suite. The archive directory remains available for repeat runs.
