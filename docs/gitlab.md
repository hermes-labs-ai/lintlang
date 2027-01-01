# GitLab Code Quality

Catch agent-configuration problems during code review. LintLang brings ambiguous
tool descriptions, mixed output formats, and missing constraints into
GitLab merge requests as Code Quality findings, with source locations, severity,
and suggested fixes.

## Add it to your pipeline

On GitLab.com, include the published [LintLang CI/CD Catalog component](https://gitlab.com/explore/catalog/rbosch1/lintlang-ci)
and name the file or directory to check:

```yaml
include:
  - component: gitlab.com/rbosch1/lintlang-ci/code-quality@1.0.1
    inputs:
      path: AGENTS.md
      fail-on: fail
      lintlang-version: "0.10.0"
```

Component `1.0.1` defaults to LintLang `0.10.0`. Keep the explicit scanner
pin if you are still using component `1.0.0`. Its default scanner `0.9.0`
can exit successfully in advisory mode when a directory contains both valid
instructions and malformed Python. With `0.10.0`, a job using `fail-on: none`
still fails on that incomplete scan and preserves both reports.
Open `lintlang-full.json` in the job artifacts to find the input error.

The default stage is `test`. Include that stage in your pipeline or set the
`stage` input to one of your existing stages, preserving existing jobs.

### Pin the source file

For a GitLab Self-Managed instance or a separately pinned source include, use
the [LintLang CI/CD template](../templates/code-quality.yml) at a fixed revision:

```yaml
include:
  - remote: 'https://raw.githubusercontent.com/hermes-labs-ai/lintlang/<ref>/templates/code-quality.yml'
    integrity: 'sha256-<hash>'
    inputs:
      path: AGENTS.md
```

Replace `<ref>` with a full commit SHA or release tag of this repository that
contains `templates/code-quality.yml`; do not use a branch. The `integrity` line
is optional and requires GitLab 17.9 or later. It makes the pipeline fail if the
fetched file differs from the one you reviewed. Compute it once for your chosen
URL:

```bash
URL='https://raw.githubusercontent.com/hermes-labs-ai/lintlang/<ref>/templates/code-quality.yml'
printf 'sha256-%s\n' "$(curl -fsSL "$URL" | openssl dgst -sha256 -binary | openssl base64 -A)"
```

If your GitLab instance hosts or mirrors this repository as a project, use the
same file as a component: `component: $CI_SERVER_FQDN/<project-path>/code-quality@<ref>`.

The component adds one job, `lintlang-code-quality`, that runs on merge requests
and the default branch. Run the default-branch pipeline first so GitLab has a
comparison report. By default, the job installs the exact LintLang version
recorded in the same revision.

| Input | Default | Use |
| --- | --- | --- |
| `path` | `AGENTS.md` | One file or directory, relative to the repository root |
| `fail-on` | `fail` | `fail` blocks on HIGH or CRITICAL findings, `review` also blocks on MEDIUM, `none` only reports |
| `baseline` | empty | A reviewed baseline file; only new findings affect the verdict |
| `lintlang-version` | the version in that revision | An exact LintLang release as `X.Y.Z`, 0.8.0 or later |
| `job-name` | `lintlang-code-quality` | A different name, to include the component more than once |
| `stage` | `test` | The pipeline stage |
| `image` | `python:3.11-slim` | An image with Python 3.10 or later and pip |

GitLab rejects values that do not match each input's allowed pattern. `path` and
`baseline` reach the shell only as literal values; CI/CD variables inside them
are not expanded.

To copy the job instead, add the [LintLang CI job](../examples/gitlab-code-quality.yml)
to your `.gitlab-ci.yml` and set `LINTLANG_SCAN_PATH` to one file or directory in
your checkout. Use `.` to scan the repository root. The job stages its reports
until both scans finish. A root scan also skips the two artifact filenames at
the root so reports left by an earlier run stay out of the input. Change
`--fail-on fail` to `--fail-on review` in the `set --` command to include
MEDIUM findings, or leave that command as `set --` for advisory checks.

Both keep the reports available when the job fails. A full JSON report is also
available as a job artifact, including scores and scan coverage details.
Reports can contain paths and matched source evidence; apply your project's
artifact access and retention rules.

To generate a report locally, run this from your repository root:

```bash
lintlang scan AGENTS.md --format gitlab --fail-on fail > gl-code-quality-report.json
```

Use the same input paths for your GitLab report and full JSON report. Choose
report destinations outside the scanned inputs; shell redirection overwrites
the destination before the scan starts.

## Read the findings

Each finding includes a rule code, description, suggested action, severity, and
repository-relative file location. Unchanged findings stay matched when unrelated
lines move, so merge requests highlight new and resolved issues. For O1, check
the scanner version as described below.

### Compare two instruction files

If `AGENTS.md` says “Always run tests.” and `CLAUDE.md` says “Never run tests.”,
scanning either file alone misses the conflict. Run one job from the repository
root with both paths and publish its output as the Code Quality report:

```bash
lintlang scan AGENTS.md CLAUDE.md --orchestration --format gitlab > gl-code-quality-report.json
```

Expect one O1 finding for this pair. The report marks one file and can quote
both instructions. The command reports the conflict without blocking the job.
Add `--fail-on review` to block on MEDIUM findings.

In scanner 0.10.0, moving either directive to another line can make GitLab
show the same conflict as resolved and new. The development version tracks
the file pair without line numbers. When upgrading, regenerate the target
branch report with the same scanner before comparing merge requests.
LintLang baseline files use a separate fingerprint.

The development scanner orders each pair by resolved path in every format.
If a mix of absolute paths, relative paths or symlinks used to put the
other file first, the primary location and GitLab fingerprint can change
once on upgrade. Subsequent scans of the same pair agree across those
path spellings.

From a source checkout, try the [wrapped instructions](../samples/fixtures/wrapped-directives/)
with the development CLI. Run from the repository root.

```bash
lintlang scan samples/fixtures/wrapped-directives/*.md --orchestration --format gitlab
```

The email conflict points to [first.md, line 5](../samples/fixtures/wrapped-directives/first.md#L5).
Its description names the opposing directive at [second.md, line 5](../samples/fixtures/wrapped-directives/second.md#L5).
With `--format sarif`, find that second line in `relatedLocations`.
Both formats use repository paths. If either file falls outside the repository,
the command fails and leaves that pair out of the report. Other valid pairs
remain visible.

### Severity

LintLang maps its severities to GitLab's categories:

| LintLang | GitLab |
| --- | --- |
| CRITICAL | blocker |
| HIGH | critical |
| MEDIUM | major |
| LOW | minor |
| INFO | info |

A finding about specific text points to that text where its source line can be
resolved. A finding about a whole prompt, tool, schema, or message points to the
start of that construct. Multiline values that transform whitespace or escapes
may also point to the enclosing value.

When several paths resolve to one file, the report includes findings from
each interpretation. Equivalent findings appear only as many times as they
occur in a single scan of that file.

Baselines and severity filters work as they do with other output formats. If an
input cannot be scanned or a finding cannot be assigned a valid source location,
the command fails with a diagnostic on standard error. This applies even to
unreadable files found by directory scans without a severity gate, since the
Code Quality array cannot represent an input error. The full JSON artifact
retains the scan details for troubleshooting.

The output follows [GitLab's Code Quality report format](https://docs.gitlab.com/ci/testing/code_quality/#code-quality-report-format).
GitLab receives the report through the CI job's `artifacts:reports:codequality`
setting; the local scanner does not upload files.
