# Get help with LintLang

For a security concern, follow the [private reporting instructions](SECURITY.md).
Keep private prompts, credentials, raw logs and personal data out of reports.

## Testing the release candidate

[Run a two-file check and compare it with the stable release](docs/rc1.md).
[Share a test result](https://github.com/hermes-labs-ai/lintlang/issues/new?template=release_feedback.yml)
even if setup stopped early. For a regression, use the bug form below
and include the last working version if you know it.

## My scan surprised me

- **A file is missing or marked `SKIPPED`.** Check the paths in the report.
  Try scanning the file directly. `SKIPPED` means LintLang inspected no
  applicable content in that file.
- **CI passed despite a finding.** Compare the verdict with your
  [failure threshold](https://lintlang.ai/docs/cli#choose-a-report-and-threshold).
  By default, the CLI reports findings without failing on the verdict alone.
  A `REVIEW` verdict trips `--fail-on review` but clears `--fail-on fail`.
- **A rule looks wrong.** [Report a bug or false positive for free](https://github.com/hermes-labs-ai/lintlang/issues/new?template=bug_report.yml)
  with the output of `lintlang --version`, the command, a small
  fictional input and the expected and actual results. Check any excerpts
  and file paths before posting.

## My scan passed, but the agent chose the wrong tool

Suppose a customer asks for an itemized bill and gets a display name.
The tool descriptions can pass a static check even when the agent calls
the directory instead of billing.

[Try the fictional billing example](https://lintlang.ai/docs/concepts#check-tool-choice-after-a-clean-scan).
Check which tools the agent saw, which it called first and what it returned.
If it tried billing on a second call, did the customer get the itemized bill?

For a paid investigation of one workflow, you can
[request a written quote from Hermes Labs](https://hermes-labs.ai/?lead_origin=lintlang-diagnosis#written-brief).
Describe the expected result, what happened and what it blocks. A fictional
example is enough for the first message.
