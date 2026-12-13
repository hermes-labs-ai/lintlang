# LintLang

Two instruction files can each pass a scan and still tell an agent to do
opposite things. Ask Claude to check them together.

> Use LintLang to compare AGENTS.md and CLAUDE.md. Show both line numbers
> for any conflicting instructions and ask me how to resolve them.

Suppose line 1 in AGENTS.md says “Always ask before sending email.” and
line 1 in CLAUDE.md says “Never ask before sending email.” LintLang 0.10.0
reports O1 at both locations in one finding. The check looks for matching
action wording, so a paraphrase may go undetected.

[Privacy policy](https://github.com/hermes-labs-ai/lintlang/blob/7d76d46d2f51239f3699ef417cee7a5552b6f1ef/integrations/claude-directory/README.md#privacy-policy) · [Documentation](https://lintlang.ai/)

## Getting started

Local scans require a shell, access to the selected files, Python 3.10+
and [LintLang 0.10.0](https://pypi.org/project/lintlang/0.10.0/) on your
path. Install the CLI separately before requesting a scan. You can also ask
Claude to inspect a tool definition for missing descriptions or unclear
parameters. This directory edition runs on request and has no automatic hooks.

Without shell access, share a redacted JSON report from a previous scan and
ask “Which findings should I address first, and what was skipped?” To produce
a report yourself, run the following in the directory containing both files.

```sh
lintlang scan --format json --orchestration -- AGENTS.md CLAUDE.md
```

## Privacy policy

The CLI analyzes files locally without network access. Claude can see the
conversation and tool output, including paths and excerpts of the scanned
text. Remove confidential material before sharing it. For private inputs,
run the CLI outside Claude and share only a redacted report.

Hermes Labs receives no files, reports or telemetry through this skill.
Claude processes your inputs and tool results under your account or
organization settings and [Anthropic’s privacy policy](https://www.anthropic.com/legal/privacy).
Use Claude’s data controls to manage conversation history. For privacy
questions contact info@hermes-labs.ai.

[Support](https://github.com/hermes-labs-ai/lintlang/issues) · [License](LICENSE)
