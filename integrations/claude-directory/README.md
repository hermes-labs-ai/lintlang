# LintLang

Did a repair remove a warning, or did the next scan miss the file?
Paste one or two redacted LintLang JSON reports into Claude. This
directory edition explains the findings and what to check next. It
does not open files, run scans or apply fixes.

[Privacy policy](https://github.com/hermes-labs-ai/lintlang/blob/7293947868fe0d48ae3eabefa00fc91ced873510/integrations/claude-directory/README.md#privacy-policy) · [Documentation](https://lintlang.ai/)

## Compare two reports

Suppose AGENTS.md says “Always ask before sending email.” and CLAUDE.md
says “Never ask before sending email.” Both files can pass individually.
A joint check reports one O1 finding with both locations. The second
file can still say PASS. Decide whether the rules apply to the same
action under the same conditions before changing either one.

To reproduce that comparison yourself, use [LintLang 0.10.0](https://pypi.org/project/lintlang/0.10.0/)
in your own terminal in a directory containing both files. The CLI is
separate from this plugin. You can also use reports you already have.

```sh
lintlang scan --format json -- AGENTS.md CLAUDE.md
lintlang scan --format json --orchestration -- AGENTS.md CLAUDE.md
```

Remove sensitive details before pasting. Keep consistent file aliases,
line numbers, verdicts, finding codes, severities and coverage fields.
Label each report with the version, options and expected files. Then ask:

> Compare these two LintLang reports. I expected AGENTS.md and CLAUDE.md
> in each. Which findings changed because of scan coverage? What should
> I fix and how can I check the result?

The joint check looks for matching action wording and can miss paraphrases.
A static scan cannot predict how an agent will behave.

## Privacy policy

The standalone CLI analyzes files locally without network access. Reports
can include paths, excerpts, evidence and suggested changes. Remove private
data from every field before sharing. This skill uses only the conversation.
It has no hooks, servers or automatic access to files.

Hermes Labs receives no files, reports or telemetry through this skill.
Claude processes your inputs under your account or organization settings
and [Anthropic’s privacy policy](https://www.anthropic.com/legal/privacy).
Use Claude’s data controls to manage conversation history. For privacy
questions contact info@hermes-labs.ai.

[Support](https://github.com/hermes-labs-ai/lintlang/issues) · [License](LICENSE)
