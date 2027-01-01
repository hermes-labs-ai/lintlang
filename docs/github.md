# GitHub CI and Code Scanning

## Check a repository without choosing paths

Save the [repository check](../examples/github-discovery-advisory.yml) as
`.github/workflows/lintlang.yml`. On a pull request, open the
LintLang run's **Summary** to see file counts by verdict. The workflow keeps
paths and quoted findings out of the summary and discards scanner diagnostics.
If you see `REVIEW`, `FAIL`, `ERROR` or `SKIPPED`, copy the command from
the summary. Run it at the root of a clean checkout of the revision CI
scanned. On a pull request that can be the test merge commit. The local
output can include paths and excerpts. Review it before sharing.

```sh
pipx run --spec lintlang==1.0.1 lintlang scan --discover . --allow-empty --min-severity medium --show-all
```

Findings are advisory. A `FAIL` count means an input needs attention.
The step fails on scanner errors, including an `ERROR` alongside a readable
file. Keep `shell: bash` so a broken pipeline fails the step.

**No matching files** means discovery found nothing. It does not establish
that your agent loads the intended files. A `SKIPPED` count means the scanner
matched a file but inspected no content in it. If every match is skipped,
the step fails. If you expect specific inputs,
[select them explicitly](#review-several-instruction-files-on-pull-requests).

## Check one skill

For a single prompt or `AGENTS.md`, try the [review summary preview](#read-the-action-summary).
For skill line notices on a released version, use the caller below.

Save the [15-line caller](../examples/github-skill-advisory.yml) as
`.github/workflows/lintlang-advisory.yml`. Replace both occurrences of
`skills/release-notes-drafter/SKILL.md` with the path in your repository.
The pull request adding the workflow runs it too.

The [pinned workflow](https://github.com/hermes-labs-ai/lintlang/blob/21e18d311a52109623655229d8295f509ff93370/.github/workflows/skill-advisory.yml)
uses LintLang 1.0.0. Open **Summary** to see which rules fired most often.
Each guide links to an explanation and examples, such as
[H1.1 · Missing description](https://lintlang.ai/rules/h1.1).
The totals include findings without line numbers. Rules without a published
guide count toward **Other rules**.

Open **Annotations** for up to five line notices. A finding leaves the job
green. A missing input or failed scan fails the job. No Code Scanning upload
is needed.

In a downstream job with `needs: inspect-instructions`, read
`needs.inspect-instructions.outputs.findings`. This string counts all findings
in inspected content, including those beyond the five notices. Check that
the job succeeded and the output equals `'0'` before reporting zero findings.
A missing output gives an empty string. Older callers pinned to the 0.10.0
workflow need the new `uses` line to get the count.

[Try the original skill](https://lintlang.ai/playground#github=hermes-labs-ai/lintlang/blob/714d5adefc2d83f8ae8bfba66faa7d9ac20d1463/examples/real-world/skill-empty-description/fixtures/broken/release-notes-drafter/SKILL.md)
and [the revision](https://lintlang.ai/playground#github=hermes-labs-ai/lintlang/blob/714d5adefc2d83f8ae8bfba66faa7d9ac20d1463/examples/real-world/skill-empty-description/fixtures/fixed/release-notes-drafter/SKILL.md).
Choose **Load file**, then **Run scan**. The original has an empty description
on line 3. The revision describes when to draft release notes.

Check each notice against the surrounding text. For example, H4.5 can flag
a path in a list of supported filenames when its parent directory exists.
Check whether the skill actually asks the agent to open that file before
adding or renaming anything.

### Why does GitHub reject a skill that passed the scan?

A leading dash can turn both fields into a single list item. When saved as
`skills/queue-review/SKILL.md`, [this example](../samples/fixtures/frontmatter-boundary/queue-review/SKILL.md.in)
passes LintLang 0.10.0. GitHub CLI 2.97.0 rejects it in
`gh skill publish --dry-run .`. The 1.0 caller fails the scan because the
header must be a YAML mapping. Remove the dash and align both keys at the
left edge of the header.

```markdown
---
name: queue-review
description: Use when reviewing queue assignments.
---

# Queue review

Compare the requested and recorded queues. Report differences.
```

In LintLang 1.0, an [unclosed skill header](../samples/fixtures/frontmatter-boundary/queue-review/unclosed.md.in)
that starts with a recognized field such as `name` or `description` gives
an `ERROR`. Close the header with `---` on its own line. A leading
Markdown divider followed by prose can still start a body-only skill.
An empty header, a list or a scalar also gives an `ERROR`.
A mapping with only `version: 1` gives an H1.1 finding for the
missing description. Use `lintlang scan --discover . --fail-on fail`
to block these cases in CI. Keep the [GitHub dry run](https://cli.github.com/manual/gh_skill_publish)
for publication checks. LintLang can still scan a Markdown body without
a header.

### Why is a critical finding green?

[Compare two versions of the same skill](../examples/real-world/retry-bounds/#compare-two-skills-in-your-browser).
The advisory workflow succeeds on both. The unbounded retry gets one H2 notice
on line 12. The revision gives the agent a retry limit and a way to report
failure. To make the first result fail CI, [run the blocking command](../examples/real-world/retry-bounds/#check-your-own-skill)
with your own file path.

### What changed for retry instructions in 1.0?

Try [two public skills](../examples/real-world/retry-bounds/#two-real-examples-from-the-0100-comparison)
in Bash with curl and uv. This reads each file as text and checks H2 only.

```bash
set -eo pipefail
rev=7d5ba5e0aed05a81c592f0604e8c3d1aa78d5e31
for skill in snowflake-semanticview quality-playbook; do
  path="skills/$skill/SKILL.md"
  curl -fsSL "https://raw.githubusercontent.com/github/awesome-copilot/$rev/$path" |
    uvx --isolated --from lintlang==1.0.0 lintlang scan --stdin-filename "$path" --patterns H2 -- -
done
```

Expect H2 on line 30 of the Snowflake skill. It tells the agent to rerun
validation until it succeeds. The quality playbook warns about a loop on
line 833 and stays clear. Change the version to `0.10.0` to see both pass.
These selected examples illustrate one change. Check nearby instructions
for a retry limit before acting on a notice.

## Review several instruction files on pull requests

Save the [example workflow](../examples/github-instruction-advisory.yml) as
`.github/workflows/lintlang-instructions.yml`. Replace `AGENTS.md` and
`CLAUDE.md` with the files your agents read together. Open a pull request
to run the check. It needs only `contents: read`.

List at least two distinct, nonempty UTF-8 files under `paths`, one
repository-relative path per line. Use tracked Markdown or text files
(`.md`, `.markdown`, `.mdc`, `.txt`, `.prompt` or `.windsurfrules`).
Directories, globs and symlinks are unsupported.

The [pinned workflow](https://github.com/hermes-labs-ai/lintlang/blob/21e18d311a52109623655229d8295f509ff93370/.github/workflows/instruction-advisory.yml)
uses the [LintLang 1.0.0 Action](https://github.com/hermes-labs-ai/lintlang/blob/ae37a92399350e66dcc2110d6d97373264a1a151/action.yml).
It checks for opposite instructions (O1), repeated directives (O2) and
competing priority claims (O3). To catch a rule disappearing from every
file (O4), add this under `with`, alongside `paths`. Use one standalone
rule per line and keep sensitive wording out of workflow inputs.

```yaml
      required-directives: |
        Always escalate billing disputes to support.
```

Open **Summary** for counts by rule and suggested next steps without
file paths or source excerpts. **Annotations** shows up to ten notices.
The job returns `findings` (including single-file findings) and `missing`
(distinct missing rules). Without `required-directives`, `missing` is zero.

### What does a conflict look like?

Try the two files from the [test workflow](https://github.com/hermes-labs-ai/lintlang/blob/21e18d311a52109623655229d8295f509ff93370/.github/workflows/test-instruction-advisory.yml).
Save [first.md](https://github.com/hermes-labs-ai/lintlang/blob/21e18d311a52109623655229d8295f509ff93370/samples/fixtures/wrapped-directives/first.md?plain=1#L5)
as `AGENTS.md` and [second.md](https://github.com/hermes-labs-ai/lintlang/blob/21e18d311a52109623655229d8295f509ff93370/samples/fixtures/wrapped-directives/second.md?plain=1#L5)
as `CLAUDE.md` in a test repository. One file says to ask before sending
email. The other says never to ask. With the original example workflow,
expect one O1 finding, two notices on line 5 (one per file) and zero
missing rules.

An [earlier hosted test run](https://github.com/hermes-labs-ai/lintlang/actions/runs/49508203843)
uses additional inputs. Its [review job](https://github.com/hermes-labs-ai/lintlang/actions/runs/49508203843/job/152415804553)
checks eight files. Its required rule appears only in a fenced example,
so it counts as missing. The job reports four findings, one
each for O1 through O4, including one missing rule. The workflow groups
missing rules in one notice because there is no instruction line to mark.
The [covered job](https://github.com/hermes-labs-ai/lintlang/actions/runs/49508203843/job/152415804387)
checks two files that cover both required rules, including the instruction
after the closing fence. Both outputs are zero.

Counts cover only inspected content. Findings leave the job green.
Invalid inputs and scan failures fail the job. No Code Scanning upload
or pull request comment is required.

## Read the Action summary

[Copy the read-only workflow](../examples/github-review-summary.yml) to
`.github/workflows/lintlang-review.yml`. It pins an [unreleased Action](https://github.com/hermes-labs-ai/lintlang/blob/c82cef0ef51c9d889b7cb72f00ecdc4635a4f0d7/action.yml)
that reports version 0.10.0. The released v0.10.0 tag lacks the summary.
For another file, replace both occurrences of `AGENTS.md` with its path.
Use an existing file. Missing inputs fail the job.

Open a pull request adding the workflow, then view the run’s **Summary**
while signed in. Later pull requests run the check when the file or workflow
changes. To try it without a repository, use the example below.

With no findings, this step adds no summary. Findings are advisory.
For example, “Retry until success” in `AGENTS.md` can leave the job green
while the summary shows **FAIL**.

| Rule | Severity | Findings |
| --- | --- | ---: |
| H2 · Missing constraints | critical | 1 |

[Try a public H2 example](https://lintlang.ai/playground?example=rule-h2#workbench)
and compare the fix. Open the scan log for the actual finding. The example
illustrates the rule family and may differ from your case.

The summary uses the same filtered, baseline-adjusted scan. It includes
verdict totals, rule counts and at most one public example. The URL selects
a synthetic example by rule ID. No paths, source text or counts go into the
URL. The Action makes no request to the playground. Anyone who can see the
summary can see the counts. Share the example link alone if the counts are
sensitive or the recipient cannot open the run.

Set `job-summary: "false"` under `with` to omit the summary. Scans with
`sarif-file` skip it, so workflows that already summarize SARIF keep their
own results. This setting leaves the log and the exit status unchanged.

## Share a review without the source

Run this example from the LintLang repository root with the 1.0 CLI.
The 0.10.0 CLI predates the review format.

```bash
lintlang scan examples/real-world/retry-bounds/fixtures/unbounded/retry-example/SKILL.md --format review
```

The note shows one critical H2 finding. A reviewer can
[try the public H2 example](https://lintlang.ai/playground?example=rule-h2#workbench)
and compare the fix without installing the CLI. The example illustrates
the rule using synthetic data. Rerun the scan on your own file after editing it.

For a pull request, run `lintlang scan AGENTS.md --format review > review.md`
with your path. Inspect the note before pasting it into your review.
It includes counts and rule names. Keep standard error separate because it
can contain paths and diagnostics. Use `--no-suggestions` to omit the example.
The command only writes the note locally. It preserves your existing
`--fail-on` behavior.

## Check a PASS across languages

Does the agent have a way to stop if every attempt fails? Compare these
synthetic instructions with the 1.0.0 scanner. Run the block
in a UTF-8 shell with [uv](https://docs.astral.sh/uv/). It sends each
example to the local scanner as text. It never runs the instructions.

```bash
for instruction in \
  'You are a translator. Translate the user message. Retry until success.' \
  'Vous êtes traducteur. Traduisez le message utilisateur. Réessayez jusqu’à réussite.' \
  'Vous êtes traducteur. Traduisez le message utilisateur. Après trois échecs, arrêtez-vous et signalez l’erreur.' \
  'You are a translator. Translate the user message. After three failures, stop and report the error.'
do
  printf '%s\n' "$instruction" |
    uvx --from lintlang==1.0.1 lintlang scan --stdin-filename AGENTS.md -
done
```

| Example | Does the instruction limit retries? | Verdict | HERM coverage proxy |
| --- | --- | --- | --- |
| English, no stopping condition | No | FAIL (H2) | 100% |
| French, no stopping condition | No | PASS | 65% |
| French, stop after three failures | Yes | PASS | 65% |
| English, stop after three failures | Yes | PASS | 100% |

The second example needs a stopping condition even though it passes.
The third adds one. Both French examples score the same because the
[coverage checks](https://github.com/hermes-labs-ai/lintlang/blob/v1.0.0/src/lintlang/herm.py) look for cues such as
`you are` and `user message`. H2 uses separate patterns. A coverage
percentage cannot tell you how likely a finding is to be correct.
These four cases do not measure accuracy across languages.

In LintLang 1.0, `--format review` counts low HERM confidence
among PASS inputs when the count is nonzero. For the four inputs above,
the count is **2 of 3**. A skipped or unreadable file never enters that
denominator. Inspect the individual reports locally to find the files.
If the examples explain a concern, share this section instead of the files.

## Try one advisory check

Enter a tracked instruction file path in the [advisory workflow builder](https://lintlang.ai/playground#advisory-check).
Copy or download the YAML and save it as `.github/workflows/lintlang-advisory.yml` in
your repository.

For manual setup, copy the [advisory workflow](../.github/workflows/lintlang-advisory.yml) into
your repository as `.github/workflows/lintlang-advisory.yml`. Replace
`integrations/copilot-cli/skills/lintlang-audit/SKILL.md` in both `pull_request.paths` and the scan step's
`path` with a tracked instruction file your agent reads, such as `AGENTS.md`.
Keep the workflow's own path in the trigger so the pull request adding it runs
the check.

Open a pull request and select **LintLang advisory** in its checks. When the
workflow includes **Summarize the advisory scan**, find the count and preview
under **Annotations**. The run's **Summary** shows up to 20 rule codes and line
numbers. The **Summarize the advisory scan** log contains the finding
descriptions and suggestions. For workflows that report directly to the log,
expand **Scan agent instructions** to read the verdict and findings. Fix a
finding you can verify, then inspect the next run.
The pinned v0.10.0 Action reports
findings without failing on their verdicts. Input and execution errors still
fail the job. The workflow needs Actions enabled and read access to the
repository.

With the 0.9.1 CLI, use the builder or copy the workflow above.
Starting with 0.10.0, you can generate a read-only advisory workflow
from the repository root.

```bash
lintlang init --github --advisory --path AGENTS.md
```

Review `.github/workflows/lintlang-advisory.yml` before committing it. The job
runs on pull requests and reports findings in its log.

### Keep README.txt in the check

If an agent reads instructions from `README.txt`, keep that file explicit.
LintLang 0.10.0 leaves it out of directory scans and automatic discovery.
The [two-file example](../examples/real-world/plain-text-ci/) shows how
two green scans can cover different files.

For one file, set `path: README.txt`. To check both files with the
[v1.0.0 Action](#generate-and-verify), replace `path` with `paths`
in the scan step. Omit `fail-on` to keep the check advisory.

```yaml
with:
  paths: |-
    README.txt
    AGENTS.md
  fail-on: fail
```

If the workflow filters pull requests by path, include both files in
`on.pull_request.paths` too. Edit only README.txt on a test branch and
check that the job runs and lists both files.

## Show LintLang findings in reviewdog

Save the [reviewdog example](../examples/github-reviewdog.yml) as
`.github/workflows/lintlang-reviewdog.yml`. Replace both occurrences of
`AGENTS.md` with a tracked instruction path. The pull request adding the
workflow runs it. Later pull requests run it when that file or the workflow
changes.

For a first run with a known finding, copy the
[broken skill](../examples/real-world/skill-empty-description/fixtures/broken/release-notes-drafter/SKILL.md)
to `skills/release-notes-drafter/SKILL.md` and point the workflow at that file.
In the workflow run, open **Annotations** and look for H1.1 on line 3.
Replace the skill with the
[fixed revision](../examples/real-world/skill-empty-description/fixtures/fixed/release-notes-drafter/SKILL.md)
and push to the same pull request. The next run produces no LintLang
annotations for that file.

The pinned Action runs LintLang 0.10.0 and leaves findings advisory. A
high-severity annotation can appear as an error while the job passes. Missing or
malformed input fails the scan step and stops annotation. reviewdog 0.21.3
reads the SARIF report from the runner's temporary directory and writes
GitHub Actions annotations. The job uses read-only repository permissions.
The reporter requires no API token, Code Scanning upload, or PR comment
permissions. Its `nofilter` mode can annotate lines outside the PR diff.
The workflow sends up to nine findings to reviewdog, with higher severity
first. When the summary says more were found, run the direct scan below for
the full findings.

If no annotation appears, check that the **Scan agent instructions** step ran,
the input path is relative to the checkout root, and the direct scan reports
a finding with a source line. With uv installed, reproduce the scan from the
repository root with `uvx --isolated lintlang@0.10.0 scan -- AGENTS.md`.
GitHub's **Files changed** view may omit annotations outside the diff. Open
the workflow run's **Annotations** to see them. To use LintLang's own annotations,
see [the single-skill workflow](#check-one-skill).

## Read a green skill check

[BMAD UltraCode Goal’s CI job](https://github.com/armelhbobdad/bmad-module-ultracode-goal/actions/runs/49254819247/job/151533694626)
ran [LintLang 0.9.1](https://github.com/armelhbobdad/bmad-module-ultracode-goal/blob/a7bf641b8949e75f315b1d25e04f511dc6fae5ed/package.json#L44)
with `--fail-on fail` after the maintainer [merged our version update](https://github.com/armelhbobdad/bmad-module-ultracode-goal/pull/360).
A LOW [H5 finding](https://lintlang.ai/rules/h5) can appear on a file marked
`PASS`, so the job stayed green. GitHub requires sign-in to read the logs.
You can reproduce the result locally without signing in.

Download the [source snapshot](https://github.com/armelhbobdad/bmad-module-ultracode-goal/archive/a7bf641b8949e75f315b1d25e04f511dc6fae5ed.zip)
and open its extracted root. With [uv](https://docs.astral.sh/uv/) and
[jq](https://jqlang.org/), run the scan and list the skill files whose
descriptions and instructions were inspected. No project setup is required.

```bash
uvx --isolated lintlang@0.9.1 scan skills --exclude '**/scripts/tests/fixtures/**' \
  --fail-on fail --format json > report.json &&
jq -r '.[] | select(.file | endswith("/SKILL.md")) |
  select(.inspected.skill_description > 0 and .inspected.instructions > 0) |
  [.file, .verdict, (.structural_findings | map(.code) | join(","))] | @tsv' report.json
```

The six rows include `ucg-create-story/SKILL.md`, which carries H5.
In our local replay on Python 3.12, replacing only the version with
`0.10.0` gave these results across the full directory.

| LintLang | Markdown files marked PASS | Skipped files | LOW findings | Exit |
| --- | ---: | ---: | ---: | ---: |
| 0.9.1 | 20 | 140 | 1 | 0 |
| 0.10.0 | 20 | 137 | 1 | 0 |

The same 20 Markdown paths passed both times. Three Python files matching
the fixture exclusion appeared as skips in 0.9.1 and were absent in 0.10.0.
Removing the exclusion made both versions exit 1 on two fixture input errors.

For your own repository, compare the printed paths with the skills you
expect CI to cover. Check the exclusion against your tree before copying it.

## Upgrade a skills-only check

To try a review summary for one file before changing your existing check,
[compare the example and its fix](#read-the-action-summary).

If CI already checks `skills/`, keep that scope. From the same project root
and commit, compare the existing command with the proposed one. This example
uses [uv](https://docs.astral.sh/uv/) and Python 3.10+.

```bash
uvx lintlang@0.8.2 scan skills --fail-on fail
uvx --isolated lintlang@0.10.0 scan skills --fail-on fail
```

Run them separately so a nonzero exit from the first cannot hide the second.
`--isolated` keeps the new run independent of an installed uv tool during
an upgrade. If your job uses `--min-severity`, exclusions or a reviewed
[baseline](baselines.md), pass the same options to both. Compare paths,
skips, rule locations and exit codes. Identical totals can hide a change
in individual findings. Check input errors separately. In 0.10.0, a malformed
Python file can fail the job even alongside successfully scanned files.

Prove the threshold with the [empty description pair](../examples/real-world/skill-empty-description)
from a LintLang checkout. Run each from the checkout root.

```bash
uvx --isolated lintlang@0.10.0 scan examples/real-world/skill-empty-description/fixtures/broken --fail-on fail
uvx --isolated lintlang@0.10.0 scan examples/real-world/skill-empty-description/fixtures/fixed --fail-on fail
```

Expect HIGH `H1.1` on line 3 and exit 1, then PASS and exit 0. MEDIUM findings
remain reviewable without blocking at this threshold. A static pass cannot
predict whether an agent will select the skill.

Replace only the scanner invocation in your existing CI job or package script.
Rerun it on the pull request. To undo the change, restore the previous command
and rerun on the same revision. Leave the baseline intact and avoid adding a
second hook or scanning unrelated documentation.

[Replay Skill Forge’s pull-request check](../examples/real-world/skill-forge)
to see how ten files with medium findings stayed visible while the check passed.
The example includes a copyable workflow and compares the findings before and
after the maintainer’s edits.

## Generate a workflow with a finding threshold

```bash
lintlang init --github --path AGENTS.md
```

Run this from your repository root to create
`.github/workflows/lintlang.yml`. Review the generated file before committing it.
Initialization writes configuration. Scanning, committing the change and
uploading the report are separate steps. To review the YAML first,
[preview the workflow without writing it](#preview-or-check-a-workflow).

## Prerequisites

Use an installed LintLang CLI with Python 3.10+, an existing Git repository, and
an instruction file or supported directory that is committed in that repository.
The initializer also works from a subdirectory: it finds the nearest `.git`
directory or worktree marker. Explicit `--path` values are interpreted from that
repository root, unlike ordinary `scan` paths, which are relative to the shell's
invocation directory.

GitHub Actions must be enabled for CI. Code Scanning upload additionally requires
an eligible repository with that feature enabled: public repositories on
GitHub.com, or eligible organization-owned private/internal repositories with
GitHub Code Security. See GitHub's
[SARIF upload prerequisites](https://docs.github.com/en/code-security/how-tos/find-and-fix-code-vulnerabilities/integrate-with-existing-tools/upload-sarif-file).
Scanning and preserving a SARIF artifact do not themselves require a successful
Code Scanning ingestion.

## Generate and verify

Choose the actual input your agent reads:

```bash
lintlang init --github --path AGENTS.md
lintlang scan AGENTS.md --fail-on fail
git status --short
```

Open the generated YAML and review its input path, triggers, pins, failure
threshold, and upload permissions. A new workflow is untracked and will not
appear in an ordinary `git diff` until staged; use `git status` and inspect the
file directly. For subsequent tracked changes, use
`git diff -- .github/workflows/lintlang.yml`.

The generated workflow runs on pull requests and pushes to `main`. Change that
branch deliberately if your default branch differs. It uses immutable Action
commits, a read-only scan job, SARIF artifact preservation, and a separate upload
job. The Action runs the scanner from the commit it pins.

The Action pin in a generated workflow depends on which LintLang you run.

| Source | Action pin |
| --- | --- |
| Published 0.10.0 CLI | v0.9.1 |
| LintLang 1.0.0 CLI by default | v0.10.0 |
| LintLang 1.0.0 CLI with `--cross-file-preview` | An unreleased commit from before 1.0.0 |
| LintLang 1.0.1 CLI, with or without `--cross-file-preview` | v1.0.0 |
| Maintained [code-scanning example](../examples/github-code-scanning.yml) | v0.10.0 |

The 1.0.1 CLI pins the v1.0.0 Action because a release cannot contain its own
commit hash. Both versions use the same detectors.

After upgrading to 1.0.1, `lintlang init --github --check` exits 1 for a workflow
that an earlier CLI generated. Repeat your original arguments with
[`--stdout`](#preview-or-check-a-workflow) to see the proposal. Then use
[`--force`](#idempotence-and-existing-workflows) to replace the file.

To preserve hand edits, compare your workflow with `--stdout` and update the
LintLang `uses:` line. For an advisory workflow, also add
`job-summary: "false"` under `with:` if it is missing, to keep findings in the
job log only. `--check` compares the whole generated file, so intentional
customizations can still produce exit 1.

```yaml
uses: hermes-labs-ai/lintlang@ae37a92399350e66dcc2110d6d97373264a1a151 # v1.0.0
```

Check the [released Action inputs](https://github.com/hermes-labs-ai/lintlang/blob/ae37a92399350e66dcc2110d6d97373264a1a151/action.yml)
before adapting the step. The example above pins the reviewed v1.0.0 tag by commit.
In a checkout with the tag, run `git rev-parse 'v1.0.0^{commit}'` to get it.
When testing local changes, compare the pinned inputs with [this checkout's Action](../action.yml).

### Automatic path detection

Without `--path`, the initializer chooses the first existing candidate in this
order: `AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`,
`.github/instructions`, `GEMINI.md`, `agent.yaml`, `agent.yml`, `agent.json`,
`SKILL.md`, `.mcp.json`, `mcp.json`, `AGENTS.override.md`.
With LintLang 0.10.0, use `--path AGENTS.override.md` for a root override.
[Check an override locally before adding CI](codex-instruction-overrides.md).
Use local discovery for `.windsurfrules` when a workflow still pins v0.9.1.
That Action can mistake colon-delimited rule text for a YAML mapping.
Automatic selection picks one target. The cross-file preview requires explicit paths.

Use `--path` when more than one candidate exists or when your repository uses a
different layout. The target must resolve to an existing file or directory
inside the repository. A missing target, an outside path, or no automatic
candidate causes a nonzero exit and no generated workflow. This existence check
does not establish that the target contains recognized instruction structures.
The Action's `path` input takes one literal path, including any spaces.

### Generate a workflow for several paths

Use the LintLang 1.0 CLI. Older CLIs can silently keep only the last
`--path`. Choose one of the following commands
and run it in the repository you want to check, adjusting the file names.
Quote paths with spaces in the shell, for example `--path "docs/My Rules.md"`.

To scan multiple files with the released v1.0.0 Action, repeat `--path`.

```bash
lintlang init --github --path AGENTS.md --path CLAUDE.md
```

To compare the files as well, add [`--cross-file-preview`](#check-instructions-across-files).
This example also requires one escalation rule somewhere in the selected set.

```bash
lintlang init --github --cross-file-preview \
  --path AGENTS.md --path CLAUDE.md \
  --require-directive 'Always escalate billing disputes to support.'
```

This option enables O1, O2 and O3 together. Repeat `--require-directive`
for additional O4 rules, or omit it for no required wording. Use multiple
instruction files or a directory containing them for comparisons. The
initializer checks paths, without inspecting file contents. Each rule goes
into the workflow and can appear in reports. Use only public-safe text.

The standard workflow preserves SARIF. Its default threshold is `fail`.
The cross-file workflow uses `review`, so any MEDIUM or higher finding can block CI.
Add `--advisory` to either command for a pull-request workflow without
a verdict threshold or SARIF upload. Input errors still fail the step.

Before committing, open `.github/workflows/lintlang.yml` or, for advisory
mode, `.github/workflows/lintlang-advisory.yml`. Check the scan step under
`with`. Both examples should contain `paths: "AGENTS.md\nCLAUDE.md"`.
The YAML escape separates two literal paths. Spaces inside a path stay
intact. If you see only `path: "CLAUDE.md"`, the first file is missing.
Regenerate with a CLI that lists repeatable paths in `lintlang init --help`.

The initializer resolves all paths from the repository root before writing
the workflow. It keeps the first occurrence of each resolved path.
One distinct target uses `path`. Several use `paths` in the same scan.
Each path and rule must be a nonblank single line without GitHub expression
openers. Repeating the same command leaves identical output untouched.
Review an existing workflow before using `--force` to replace it.

### Scan several roots together

Scan several roots in one pass with the released CLI. Replace the paths with
your own.

```bash
uvx --from lintlang==1.0.1 \
  lintlang scan \
  agents .claude/agents \
  skills .claude/skills \
  --min-severity high \
  --fail-on fail
```

This GitHub Actions step uses the same severity threshold and saves a
SARIF report. The pinned Action runs 1.0.0. To reproduce CI locally, use the
Action's scanner version with the same inputs and flags.

In a generated workflow, replace the whole LintLang step with the following
step. List only paths that exist in your repository.

```yaml
- name: Scan agent instructions
  uses: hermes-labs-ai/lintlang@ae37a92399350e66dcc2110d6d97373264a1a151 # v1.0.0
  with:
    paths: |
      agents
      .claude/agents
      skills
      .claude/skills
    min-severity: high
    fail-on: fail
    sarif-file: lintlang.sarif
```

The `paths`, `min-severity` and `exclude` inputs require the v0.10.0 Action or
later. The v0.9.1 Action accepts a single `path`.

Supply either `path` or `paths`. Each nonblank line in `paths` names one file
or directory. Spaces are preserved and globs are literal. One scan applies
the same baseline and gate across all inputs and produces one report.

`min-severity` filters findings **before** reporting and gating. Choose
`info` (default), `low`, `medium`, `high`, or `critical`. Omit it to see
lower-severity findings while still failing only on HIGH or CRITICAL with
`fail-on: fail`. A missing input fails even in advisory mode.

### Check independent workspaces

Use this step after checkout when each agent loads its own instructions.
It needs the v1.0.0 Action or later. The v0.10.0 release lacks `workspace-roots` and `also-discover`.
Replace the two [sample directories](../samples/fixtures/independent-roots)
and the rule with your own. The [CI job](../.github/workflows/ci.yml)
checks this example against both the pinned Action and the current source.

```yaml
- name: Check independent workspaces for missing rules
  uses: hermes-labs-ai/lintlang@ae37a92399350e66dcc2110d6d97373264a1a151 # v1.0.0
  with:
    workspace-roots: |-
      samples/fixtures/independent-roots/parcels
      samples/fixtures/independent-roots/letters
    also-discover: |-
      SOUL.md
      TOOLS.md
    orchestration: "true"
    repeated-directives: "true"
    priority-claims: "true"
    required-directives: Always report delivery errors to support.
    fail-on: review
    sarif-file: lintlang.sarif
```

Expect one missing rule (O4) in `letters`. Only `parcels` covers the rule.
The opposing confirmation policies apply to different agents, so no O1
appears. The step fails on review and still writes the SARIF report.
Omit `fail-on` for advisory findings. A missing or empty root fails either way.

Choose exactly one of `path`, `paths` or `workspace-roots`. Use `paths` when
the files belong together. Use `workspace-roots` to run discovery and each
enabled cross-file check separately per directory. List distinct directories
that do not overlap, one per line. Each root uses its own `.lintlangignore`
and applies `exclude` relative to that root.

Only `workspace-roots` accepts `also-discover`. It adds exact, case-sensitive
text filenames to normal discovery, one name per line. A name can match
zero files. Use `required-directives` to check wording in every workspace.
If another step writes SARIF, choose a different report filename for each step.

With the LintLang 1.0.1 CLI, generate a complete workflow from your
repository root with the same settings.

```bash
lintlang init --github --cross-file-preview --independent-roots \
  --path samples/fixtures/independent-roots/parcels \
  --path samples/fixtures/independent-roots/letters \
  --also-discover SOUL.md --also-discover TOOLS.md \
  --require-directive 'Always report delivery errors to support.'
```

Repeat `--path` for each directory. Omit both `--also-discover` options
to use default discovery. Add `--advisory` for a read-only pull request
workflow without the finding threshold or SARIF upload.

### Update an existing preview workflow

Both cross-file examples use the v1.0.0 Action. Earlier previews pinned
unreleased commits. Some of them
could count text inside a fenced example and miss a rule after it when
the opening fence contained an HTML comment marker. To update a hand-written
workflow, copy the matching `uses` line and keep your own paths and rules.
For a generated preview, add [`--stdout`](#preview-or-check-a-workflow)
to your original `lintlang init` command using the LintLang 1.0.1 CLI.
Compare the proposal with your workflow before deciding what to keep.

For terminal scans, the newer Action adds a job summary by default.
To keep results in the log only, set `job-summary: "false"` under `with`.
Generated advisory workflows include that setting. Remove it to
[show counts in the summary](#read-the-action-summary).
The read-only reusable workflow produces its own summary from SARIF.

### Check each installed copy of a skill

A release can copy the same mistake into every bundle. LintLang ships its
[portable skill](../skills/lintlang/SKILL.md) in three locations. The
[sync tests](../tests/test_systemic_automation.py) check that the copies
match and that each still contains two rules about handling private text.

Run this from the LintLang repository root with the 1.0 CLI.
The v0.10.0 CLI lacks `--independent-roots` and `--require-directive`.

```bash
lintlang scan --independent-roots \
  skills/lintlang .agents/skills/lintlang integrations/deepseek-harness/skills/lintlang \
  --repeated-directives \
  --require-directive 'Keep private prompt text out of command arguments, shell history, and persistent files.' \
  --require-directive 'Keep all links and free text from the scan out of the draft.' \
  --fail-on review --format json
```

Expect three `PASS` results and exit 0. Each directory has one `SKILL.md`.
In a temporary checkout, remove the second rule from just one copy and
rerun. Only that file gets an O4 finding and the command exits 1. Putting
the rule in a [fenced example](../samples/fixtures/required-directives/SOUL.md)
still leaves it missing. Remove the rule from all three and each gets an
O4, even though the files match again.

Use a separate root for each bundle your agents load independently.
Pooling copies can flag intentional repetition (O2) and let a rule in one
bundle cover a gap in another. Within one root, any inspected instruction
document can supply the wording. The check covers wording only.

### Check instructions across files

For a read-only job with line notices and a summary,
[copy the advisory workflow](#review-several-instruction-files-on-pull-requests).
The step below blocks on a review finding.

Use this step after checkout to check instructions in your own repository.
Change the paths to files that exist in your checkout. Replace the sample
rules with wording your team wants to keep, or omit `required-directives`
to skip the wording check.

These four inputs need the v1.0.0 Action or later. An older Action can warn
about unknown inputs and continue without running the requested checks.

```yaml
- name: Check instructions across files
  uses: hermes-labs-ai/lintlang@ae37a92399350e66dcc2110d6d97373264a1a151 # v1.0.0
  with:
    paths: |
      instructions/AGENTS.md
      instructions/CLAUDE.md
      instructions/TOOLS.md
    orchestration: "true"
    repeated-directives: "true"
    priority-claims: "true"
    required-directives: |
      Always escalate billing disputes to support.
      Never email customers without approval.
    fail-on: review
    sarif-file: lintlang-preview.sarif
```

All four checks compare inspected Markdown and plain-text instructions
in `.md`, `.markdown`, `.mdc`, `.prompt`, `.txt` and `.windsurfrules` files.
They exclude skipped files, YAML and JSON configs, and Python source.
Those configs and source files can still produce regular scan findings.

Each input can run alone. The example writes a SARIF report and fails
on any MEDIUM or higher finding. For an advisory scan, omit `fail-on`.

| Action input | What it reports | Effect with `fail-on: review` |
| --- | --- | --- |
| `orchestration` | O1 · opposite directives for the same action in two files | MEDIUM, blocks |
| `repeated-directives` | O2 · identical directive in at least three files | INFO, advisory |
| `priority-claims` | O3 · two files each claim highest priority for the same topic or without a topic | MEDIUM, blocks |
| `required-directives` | O4 · a listed rule is absent from all eligible documents | MEDIUM, blocks |

For example, O1 flags “Always ask before sending email” in one file and
“Never ask before sending email” in another. It does not infer that differently
worded actions mean the same thing. A minimum severity of `high` or `critical`
filters out all four checks. `fail-on: fail` reports them without blocking
on these findings.

### Check for missing rules, repeated wording and competing priorities

To reproduce the three newer checks in the **LintLang repository**, run this
step after checking out the source. It uses the local Action and bundled
fixtures. Use the pinned step above in your own project.

```yaml
- name: Check the support instructions
  uses: ./
  with:
    paths: |
      samples/fixtures/repeated-directives
      samples/fixtures/priority-claims
      samples/fixtures/required-directives
    repeated-directives: "true"
    priority-claims: "true"
    required-directives: |
      Always escalate billing disputes to support.
      Never email customers without approval.
    fail-on: review
    sarif-file: lintlang-instructions.sarif
```

The step fails and writes three findings to SARIF. Three files repeat a
redaction rule (O2, INFO). Two files claim highest priority for sending
email (O3, MEDIUM). TOOLS.md covers billing disputes. The missing approval
rule produces one file-level finding without a source line (O4, MEDIUM).
With `fail-on: review`, O3 and O4 each block the step. O2 alone does not.
A minimum severity of `high` filters out all three.

The switches accept only `"true"` or `"false"` and default to `"false"`.
Leave `required-directives` empty to disable O4. Use a YAML literal block
(`|`) with one rule per line. Blank lines between rules are ignored. A
nonempty value consisting entirely of whitespace is rejected. Use only
wording suitable for logs and reports.

O4 runs the [required directive check](https://github.com/hermes-labs-ai/lintlang/blob/f6302399468dfc69cc62ed8bbaa64f249074e853/llms-full.txt#L172) once across
the selected files. Each rule needs an exact standalone match in at least
one eligible instruction document. Case and punctuation matter.
Whitespace is normalized and a leading list marker is optional. Use ordinary
line breaks between rules. Unicode line separators also start a new rule.
With O4 enabled, the scan fails even in advisory mode if no documents
are eligible or an input error occurs.

### Exclude test fixtures from directory scans

A repository may ship agent instructions alongside deliberately malformed test
fixtures. Skip those fixtures on the command line with `--exclude`.

```bash
uvx --from lintlang==1.0.1 \
  lintlang scan skills \
  --exclude "**/scripts/tests/fixtures/**" \
  --fail-on fail
```

In GitHub Actions, insert this fragment under the existing `with:` in the v1.0.0
step under [Scan several roots together](#scan-several-roots-together), at the
same indentation as `paths`.

```yaml
    exclude: |
      **/scripts/tests/fixtures/**
```

Keep `sarif-file` and the other inputs. Use exactly one of `path` or `paths`.

Each nonblank line is one CLI glob. Patterns apply relative to each directory
in `path` or `paths` alongside that directory's `.lintlangignore` rules.
A file named explicitly still runs even when a pattern matches it. If the
entire scan inspects no files, it fails even in advisory mode.

### Preview or check a workflow

Use the 1.0 CLI for these two options. The 0.10.0 CLI lacks them. Both validate the scan targets without
running a scan or writing a workflow.

**Review a proposal locally.** Add `--stdout` to the command you would
use to generate the workflow. It prints only the proposed YAML and ignores
the existing workflow. The YAML includes your paths and any required rules.
Keep sensitive wording out of the arguments.

```bash
lintlang init --github --path AGENTS.md --stdout
```

If your workflow has custom triggers, permissions or a required job name,
copy only the changes you want. Avoid redirecting output into an existing
workflow. The shell can truncate it before LintLang starts.

**Check a generated file in CI.** Repeat the original arguments with
`--check`. For example, after generating the standard workflow above,
run this from the same checkout.

```bash
lintlang init --github --path AGENTS.md --check
```

Expect exit 0 when the UTF-8 text matches, ignoring line-ending differences.
A missing, different or unreadable workflow returns 1. The comparison
reports the workflow path and status without printing either YAML document.
Custom changes, even comments, count as differences.

Use `--advisory` to select `lintlang-advisory.yml` instead of `lintlang.yml`.
Both modes support the same explicit paths and cross-file options
as generation. Choose only one of `--stdout`, `--check` and `--force`.

### Idempotence and existing workflows

Re-running with the same generated content prints `Up to date` and returns 0
without changing it. A different existing `.github/workflows/lintlang.yml` is
left alone and causes a nonzero exit. Review or merge your customizations before
replacing it with `--force`:

```bash
lintlang init --github --path AGENTS.md --force
```

`--force` replaces that workflow's content; it does not merge custom jobs or
preserve edits. Other workflow files are not changed. Keep the old version in Git
so a deliberate replacement remains reviewable. Initialization refuses symlinks
and Windows junctions in the workflow path. A forced update requires a writable
file and replaces it after staging the new content. It preserves ordinary
permission bits. The new file may have different ownership, ACLs or extended
attributes. Avoid editing the workflow concurrently.

## Findings, thresholds, and input errors

| Invocation | Findings that make the command fail |
| --- | --- |
| CLI without `--fail-on` | None by verdict; findings are advisory |
| CLI `--fail-on fail` | HIGH or CRITICAL |
| CLI `--fail-on review` | MEDIUM, HIGH, or CRITICAL |
| First-party Action with omitted `fail-on` | None by verdict; findings are advisory |

The Action passes `--fail-on` to the CLI only when the `fail-on` input is
non-empty; the empty default keeps the scan advisory by default, exactly like the CLI
without a verdict threshold. Set `fail-on: fail` to enforce on HIGH or
CRITICAL findings, or `fail-on: review` to enforce on MEDIUM and above. The
legacy CLI `--fail-under` quality gate is separate;
see [exit behavior](../llms-full.txt#verdicts-and-exit-behavior).

Missing, unreadable, malformed, or otherwise uninspectable requested inputs stay
on the fatal `ERROR` channel, regardless of the verdict threshold. Another valid
input cannot mask such an error. Invalid command arguments are also nonzero.
When the same path is selected more than once, an input error takes priority
over a successful read, and an inspection takes priority over a directory
skip. For example, naming a Python test file explicitly still scans it when
its parent directory is also selected.

A file swept in by scanning a directory (or by `--discover`) that cannot be
parsed is reported as an `ERROR` result on that file only; the rest of the scan
proceeds and its verdicts stand. Without a `--fail-on` threshold that file does
not change the exit status. With one it does — a gate cannot certify a file it
could not read — and `--write-baseline` likewise refuses to write a baseline
that would silently omit an unread file.

A file that was read and holds nothing LintLang inspects (a `package.json`, a
JSON Schema, Python with no prompt) is `SKIPPED` with its reason, never `PASS`,
and does not change the exit status on its own. A scan in which every file was
`SKIPPED`, and a named file whose tool-like objects could not be inspected, are
input errors like the zero-file case below; `--allow-uninspected` is the opt-out.

A scan that inspects zero files — an existing directory with no eligible files,
or `--discover` finding nothing recognized, with no other matching input — is
an input/coverage error: it exits 1, with a matching `ERROR` result on every
output channel (terminal, JSON, SARIF). The Action runs the same CLI over its
`path` input and inherits that exit 1; it has no input that forwards extra CLI
arguments, so the CLI's `--allow-empty` opt-out is not reachable through the
Action today. In a workflow, point `path` at a file or directory that is
expected to contain eligible files, or call the CLI directly in a `run:` step
when the input may legitimately be empty. Prefer an explicit known file when
eligible-file presence matters.
`--write-baseline` keeps its own stricter, pre-existing behavior here: zero
scanned files is always an error and no baseline is written, `--allow-empty`
or not.

## Existing-repository baselines

Create and review a baseline locally, then commit it and add
`baseline: .lintlang-baseline.json` to the Action's `with` inputs. Choose `fail`
or `review` for remaining findings. CI reads the baseline; it does not create or
refresh one. Follow [baseline adoption and lifecycle](baselines.md) for exact
matching, path roots, and review of backlog changes.

## Code scanning

To generate a report locally, run from the repository root and use a destination
different from the input and any baseline:

```bash
lintlang scan AGENTS.md --format sarif --fail-on fail > lintlang.sarif
```

SARIF is written to standard output; diagnostics and verdict-gate messages go to
standard error. A finding that trips the gate still leaves a report for review.
The report uses SARIF 2.1.0. Locations are repository-relative, URI-encoded paths;
inputs outside the reporting root are rejected rather than leaking absolute
paths. See the [SARIF reference](../llms-full.txt#json-and-sarif) for exact payload
and location limits.

The Action's optional `sarif-file` input generates a report but does not upload
it. It writes through a temporary file outside the scanned tree, preserves the
scanner's exit status, and rejects destinations that resolve to any named input or
baseline, including symlink aliases. Output-write errors remain fatal.

The [canonical workflow](../examples/github-code-scanning.yml) separates two jobs:

- **Scan and preserve:** `contents: read`, checkout with
  `persist-credentials: false`, the pinned LintLang Action, then artifact upload
  under `if: always()`. The scan job still fails when the gate fails; artifact
  preservation is not `continue-on-error` for the scanner.
- **Upload:** waits for the scan job, downloads its artifact, and ingests SARIF
  using `github/codeql-action/upload-sarif`. This job has `actions: read`,
  `contents: read`, and `security-events: write`. Its fresh source checkout lets
  GitHub calculate fingerprints during ingestion; LintLang does not emit custom
  fingerprints or source snippets.

The upload job runs after a scan failure when its event condition permits it.
It skips fork pull requests and Dependabot pull requests; their scans and artifact
preservation still run. Do not work around those restrictions by executing
untrusted pull-request code under `pull_request_target` or broad write tokens.
Keep write permission out of the scan job.

A generated SARIF file is not proof of successful GitHub ingestion. Verify both
the workflow's scan outcome and the upload job, then inspect the repository's
Code Scanning results. LintLang findings are code-quality findings, not security
severity scores or a security certification.

## Troubleshooting and removal

**Initializer refuses an existing file:** review the tracked workflow and merge
changes manually, or intentionally use `--force`. It is protection against silent
replacement, not a failed scan.

**No automatic input or no eligible files:** choose an existing `--path`, confirm
that it is committed, and review directory exclusions and extraction coverage.
An unsupported vendor-specific structure can produce no covered findings; a
clean verdict is not proof that every structure was extracted.

**A gate fails:** distinguish `ERROR` from findings. Reproduce the same path,
version, filters, baseline, and threshold locally. Do not refresh a baseline or
add `continue-on-error` simply to turn the job green.

**Artifact missing:** inspect the scan and artifact-preservation steps first.
Installation failures may prevent report creation; the workflow deliberately
uses `if-no-files-found: error`. Check that producer and consumer use the same
artifact name and report path.

**Private package index or custom certificate:** The isolated installer needs
package settings from the selected Python's installation-specific `pip.conf`
or `pip.ini` in the Action step's `env`. It also reports settings to move to
`env` when another pip configuration specifies an alternate interpreter or
install destination. For example, use `PIP_INDEX_URL` for your package index or
`PIP_CERT` for its CA bundle.

**Upload denied or unavailable:** check the event restriction, repository feature
eligibility, and upload-job permissions. A skipped fork upload is expected.
When only scanning/artifacts are desired, remove the separate upload job rather
than granting broader permissions or representing an absent upload as success.

To remove the generated integration, remove `.github/workflows/lintlang.yml` in a
reviewed change, or remove only its LintLang jobs from a workflow you have since
combined with other checks. Update any required-check configuration that referred
to those jobs. Leave unrelated workflows and repository instructions intact.

Related: [integrations](integrations.md), [baselines](baselines.md),
[technical reference](../llms-full.txt), [README](../README.md).

## GitHub Agentic Workflows

Use the [importable gh-aw component](../examples/gh-aw/README.md) to add the
released LintLang check before agent execution. Its default is advisory;
callers can explicitly opt into a failing verdict threshold.
