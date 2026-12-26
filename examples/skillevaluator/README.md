# Check skill instructions alongside SkillEvaluator

Run SkillEvaluator's `quality-check` and optionally ask LintLang to review
`SKILL.md`. The wrapper writes the native report under `quality/` and the
LintLang advisory to `lintlang-advisory.json` in the same output directory.
Both checks are static. They require no model key and do not run the skill or
measure how an agent responds.

From the LintLang checkout, run the native check with [uv](https://docs.astral.sh/uv/):

```bash
skill_dir=/path/to/your-skill
uv run --isolated --no-project --python 3.13 --with 'skillevaluator==1.4.0' \
  python examples/skillevaluator/check.py "$skill_dir" --output reports/quality-only
```

Add LintLang explicitly to use both released tools:

```bash
uv run --isolated --no-project --python 3.13 --with 'skillevaluator==1.4.0' \
  --with 'lintlang==0.10.0' python examples/skillevaluator/check.py "$skill_dir" \
  --lintlang --output reports/quality-and-lint
```

The wrapper uses the native quality exit code and a minimum score of 80
unless you pass `--min-score`. Use a new output directory outside the skill
each time. The LintLang advisory is `disabled` without the flag, `unavailable`
if the requested CLI is missing, and `error` if the scan could not be
confirmed. A completed scan is `clean` when it inspected the instructions
and reported zero findings. `findings` shows the version, verdict, rule,
reported file and line, and a suggestion when available. Review these fields
locally before sharing a report because they can contain source-derived text.

## Replay an output-format conflict

Run NVIDIA's [public terminal starter](https://github.com/NVIDIA/SkillEvaluator/blob/eedaa7fc96a1890e64274bc699f1cdd127508c5b/examples/starter/README.md)
from that SkillEvaluator checkout with the evaluator version used here:

```bash
uv run --isolated --no-project --python 3.13 --with 'skillevaluator==1.4.0' \
  python scripts/demo_starter.py --output reports/starter-1.4
```

Replace instruction 3 in `reports/starter-1.4/text-analyzer/SKILL.md` with these
two requirements on the same line:

```md
3. Return only JSON. Return only XML.
```

Run the optional scan as above, pointing `skill_dir` at the edited copy.
With SkillEvaluator 1.4.0 and LintLang 0.10.0, the native quality result is
88.8/100 and passes at 80. The advisory reports `REVIEW` and one medium `H6`
for the competing JSON and XML output formats. The H6 line is the document
anchor. Read both requirements and keep the one the caller needs.

Delete `Return only XML.` and rerun with a new output directory. The native
quality result stays the same and the advisory becomes `clean` (`PASS`).
Putting `Return only XML.` in a fenced example instead also leaves the
advisory clean. H6 can also flag valid format branches and inline quotes.
For example, 0.10.0 flags `If the user requests JSON, respond in JSON.
Otherwise respond in Markdown.` Review the surrounding instructions before
editing. Use a separate live evaluation to check whether an agent follows the
format.
