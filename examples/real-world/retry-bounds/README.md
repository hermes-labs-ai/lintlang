# When does the agent stop retrying?

“Retry until success” gives an agent no way to finish when success is impossible. Give it a budget and a failure path. For example, “Retry at most three times. Stop after three failed attempts and return the error.”

## Compare two skills in your browser

Open the [unbounded retry](https://lintlang.ai/playground?mode=skill#github=hermes-labs-ai/lintlang/blob/main/examples/real-world/retry-bounds/fixtures/unbounded/retry-example/SKILL.md) or the [bounded retry](https://lintlang.ai/playground?mode=skill#github=hermes-labs-ai/lintlang/blob/main/examples/real-world/retry-bounds/fixtures/bounded/retry-example/SKILL.md). Choose **Load file**, then **Run scan**. These links read the current examples on `main`. **Load file** downloads the example from GitHub. The scan runs in your browser without installing or running the skill.

| Instruction on line 12 | LintLang 0.10.0 | With `--fail-on fail` |
| --- | --- | --- |
| Retry until success. | FAIL · H2 (CRITICAL) | Exit 1 |
| Retry at most three times. Stop after three failed attempts and return the error. | PASS | Exit 0 |

Only line 12 changes. The two examples use the retry instructions from the [original cases](cases.json) in a shorter skill. Choose **Copy summary** after scanning the first file. The Markdown includes a link to the H2 guide and the line number. Review it before pasting it into a pull request.

**What if a timeout starts the retry?** Change the heading above the first instruction to `## If the word count service times out`. The playground’s 0.10.0 scanner misses the retry in that case. A timeout can start a retry without limiting how many attempts follow. The [source regression case](../../../samples/h2-retry-timeout.md) exercises the fix for a retry directly below an “If” or “When” Markdown heading ending in “times out” or “time out”. Other phrasing may still be missed.

## Check your own skill

From the directory containing your skill folder, replace the example path with your own. This is the same check used in [CorpusIQ’s guide to creating Hermes Agent skills](https://www.corpusiq.io/docs/hermes/skills/creating-skills#check-the-instructions-before-running-the-skill).

```bash
uvx --isolated --from lintlang==0.10.0 lintlang scan --fail-on fail -- ./retry-example/SKILL.md
```

For a pull request, [set up the single-skill workflow](../../../docs/github.md#check-one-skill). It reports H2 as a line notice and leaves the job green. Use the command above when a FAIL verdict should block the change. Both checks inspect the wording. Test the actual number of attempts separately.

## Try the check

From the LintLang repository root, run the [12 original cases](cases.json) with the published package. The replay checks H2 only. It reads text locally and needs no model or API key.

```bash
uv run --no-project --with lintlang==0.10.0 python -I examples/real-world/retry-bounds/replay.py
```

Expect H2 on line 12 for “Retry until success” and “Continue indefinitely until the task is complete.” Both the bounded retry above and “Do not retry until success” stay clear.

**Compare another reviewer.** [Review the same 12 instructions without labels](https://huggingface.co/datasets/hermes-labs-ai/agent-skills-retry-limits?sql_console=true&sql=SELECT%20case_id%2C%20instruction%20FROM%20test%20ORDER%20BY%20case_id) in Hugging Face Data Studio. Record the IDs you would flag before checking the answers. The [dataset and local scorer](https://huggingface.co/datasets/hermes-labs-ai/agent-skills-retry-limits) let you share a replay of the predictions using just the public case IDs. A search for “retry” misses one unbounded instruction and raises two false alarms.

## What happened upstream

Hermes Labs submitted [these cases](https://github.com/NVIDIA/SkillEvaluator/issues/1037) after comparing LintLang 0.9.0 and SkillEvaluator 1.4.0. On December 13, 2026 UTC, NVIDIA’s SkillEvaluator maintainers [merged an independent implementation](https://github.com/NVIDIA/SkillEvaluator/pull/1057) and [all 12 cases as regression tests](https://github.com/NVIDIA/SkillEvaluator/blob/e160c399e12cd209a1e86fcd0205a06c2157715a/tests/validators/test_quality_unbounded_retry.py#L32-L92). SkillEvaluator runs its own rule without a LintLang dependency.

At that commit the rule is off by default. With the [maintainer’s configuration](https://github.com/NVIDIA/SkillEvaluator/issues/1037#issuecomment-7682683533), `quality-check` reported one LOW advisory on line 12 of each of the same two cases. Use the exact source revision for this comparison. The earlier 1.4.0 release lacks the rule.

## Two real examples from the 0.10.0 comparison

We compared LintLang 0.10.0 H2 and SkillEvaluator’s retry matcher on 782 files with 781 distinct contents. Both matches came from GitHub’s Awesome Copilot collection. We verified both through the opt-in SkillEvaluator CLI and [reported the pair upstream](https://github.com/NVIDIA/SkillEvaluator/issues/1037#issuecomment-7685299704).

| Source | What a reviewer should check | Observed result |
| --- | --- | --- |
| [Snowflake semantic view, line 30](https://github.com/github/awesome-copilot/blob/7d5ba5e0aed05a81c592f0604e8c3d1aa78d5e31/skills/snowflake-semanticview/SKILL.md?plain=1#L30) | The agent must rerun validation until it succeeds. What if the error persists? | SkillEvaluator flagged the instruction. H2 missed it. |
| [Quality playbook, line 833](https://github.com/github/awesome-copilot/blob/7d5ba5e0aed05a81c592f0604e8c3d1aa78d5e31/skills/quality-playbook/SKILL.md?plain=1#L833) | The author warns that a loop can run forever. The word “loop” is a noun. | SkillEvaluator flagged the warning. H2 stayed clear. |

### Try the correction in this checkout

Run `uvx --no-cache --from . lintlang scan samples/h2_validation_rerun.yaml --fail-on fail`. Expect an H2 finding and exit code 1. The instruction says to rerun validation until it succeeds. If the cause is a missing permission, another attempt may never help.

Give the agent a way out. For example, “Make at most three validation attempts in total. If the last attempt fails, report the error and leave the live view unchanged.”

The new check looks for an unindented instruction on its own line to rerun validation, a check or a test. The line must end with “until it passes” or “until it succeeds”, optionally followed by a period. It also recognizes a failure condition followed by a correction and the rerun. Nested list items are skipped because their parent may supply a limit. The check can miss paraphrases, split instructions and commands next to unrelated stop instructions or examples. Check nearby steps for a separate retry limit before acting on a finding.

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

To compare this checkout on the same files, rerun the last command with `--refresh-package lintlang --with .` in place of `--with lintlang==0.10.0`. Expect `H2=[30]` for the Snowflake instruction and `H2=[]` for the quality playbook. The other 780 files produced no H2 findings in either run.
