# LintLang

Did a warning disappear because the wording changed, or because a check
missed part of the text? This Claude Directory edition interprets one or
two redacted LintLang reports pasted into the conversation. It does not
perform scans or take actions outside the conversation.

[Privacy policy](https://github.com/hermes-labs-ai/lintlang/blob/c821332d8788e36b48480e53e184003b6d5dbbc4/integrations/claude-directory/README.md#privacy-policy) · [Support](https://github.com/hermes-labs-ai/lintlang/issues)

## Try a report

Two instructions for order confirmations disagree about delivery dates.
Here is a shortened LintLang 0.10.0 report for those two texts, with
labels A and B. Paste this example into Claude and ask “Why does B pass
if these instructions conflict?”

```json
[
  {
    "label": "A",
    "verdict": "REVIEW",
    "structural_findings": [
      {
        "code": "O1",
        "severity": "medium",
        "location": "A:1 vs B:1",
        "evidence": "Always include the delivery date. | Never include the delivery date."
      }
    ]
  },
  {
    "label": "B",
    "verdict": "PASS",
    "structural_findings": []
  }
]
```

**One conflict involves both texts.** The joint check records the finding
once, under A. B's PASS does not resolve it. If the rule depends on whether
the date is confirmed, a possible revision is “Include a confirmed delivery
date. Otherwise say the date is pending.” Which policy applies is a human
decision.

For a comparison, label the reports “before” and “after” and keep the same
aliases. Include whether the texts were checked together and what each
check inspected, skipped or could not read. Individual passes cannot
resolve a conflict found by a joint check.
If B disappears from the second report, the repair remains unverified.
The O1 check can miss paraphrases. Static analysis cannot establish how a
system behaves in use.

## Privacy policy

Use synthetic or redacted report text only. Remove confidential details,
personal information and identifying excerpts from every field before
pasting. LintLang for Claude Directory uses only the conversation.
Hermes Labs receives no reports or telemetry through this skill.

Claude processes the text under your account or organization’s data
controls and [Anthropic’s privacy policy](https://www.anthropic.com/legal/privacy).
Privacy contact: info@hermes-labs.ai.

[Support](https://github.com/hermes-labs-ai/lintlang/issues) · [License](LICENSE)
