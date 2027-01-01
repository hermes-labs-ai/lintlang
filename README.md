<div align="center">

# LintLang

<img src="https://raw.githubusercontent.com/hermes-labs-ai/lintlang/main/assets/lintlang-header.jpg" alt="LintLang — Don’t play language games." width="460">

</div>

**Catch broken paths, conflicting instructions and missing tool descriptions before your agent runs.**

[LintLang](https://lintlang.ai/) is a static linter for AI agents. It checks `AGENTS.md`, `CLAUDE.md`, `SKILL.md`, prompts and tool definitions locally, without a model or API key.

**Upgrading to 1.0?** Read the [1.x compatibility commitments](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/compatibility.md#stability-in-1x) and compare reports on the same inputs before switching a blocking check.

## Quickstart

From the project root, run this with [uv](https://docs.astral.sh/uv/) and Python 3.10+.

```bash
uvx --isolated lintlang scan --discover . --orchestration
```

<a name="try-one-instruction"></a>
No uv? On macOS or Linux, [install LintLang with pip in a virtual environment](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/guide.md#quickstart): `python3 -m venv .venv`, `./.venv/bin/python -m pip install lintlang==1.0.1`, `./.venv/bin/lintlang --version`, then use `./.venv/bin/lintlang` in place of `uvx --isolated lintlang`. The linked guide has Windows PowerShell steps. No files yet? [Try one instruction](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/guide.md#try-one-instruction) in an empty folder.

This checks each agent file it finds and also compares instructions across those files. For example, put `Always run tests` in `AGENTS.md` and `Never run tests` in `CLAUDE.md`. LintLang 1.0.1 prints:

```text
  SUMMARY — 2 of 2 inputs inspected in 0.02s
  1 REVIEW, 1 PASS — 1 MEDIUM
  ~ [MEDIUM] O1: AGENTS.md:1 vs CLAUDE.md:1  Two instruction files give opposite explicit directives for the same action: 'Always run tests' and 'Never run tests'.
    → Review both instructions and reconcile them, or state the conditions that make each one apply.
  Use --show-all for all findings, evidence and confidence details.
```

`--orchestration` compares direct opposites, such as “always” and “never”, when the rest of the wording matches. It misses reworded conflicts. LintLang 1.0.1 also misses matching rules that contain inline code, such as a command in backticks, or that start in bold. It can report a false conflict when no agent reads both files, or when two commands differ only in spaces inside quotes.

Findings are advisory by default. Add `--fail-on review` to make this example exit 1.

[Try this example in your browser](https://lintlang.ai/playground/instruction-conflicts) without installing anything. Click **Scan both files** to see the conflict. The browser uses `--fail-on review`. In `CLAUDE.md`, change `Never run tests.` to `Always run tests.` and scan again. Both files should pass.

To check each file on its own, omit `--orchestration`. Both files pass even when the instructions conflict.

```bash
uvx --isolated lintlang scan --discover .
```

For `REVIEW` or `FAIL`, start with the reported file and line. Check the suggested fix, edit the file and scan again. Use `--show-all` to see every finding.

## What LintLang catches

DeerFlow could select the right skill and still look for its script in the wrong folder. LintLang [flagged the mismatch](https://github.com/bytedance/deer-flow/pull/5656) between `vercel-deploy` and `vercel-deploy-claimable`.

**[Try the original](https://lintlang.ai/playground#deerflow-before)** → `REVIEW` (`H1.9`) · **[Try the merged fix](https://lintlang.ai/playground#deerflow-after)** → `PASS`

In your browser, choose **Load file**, then **Run scan**.

A default scan checks files separately. [Replay a conflict across two files](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/guide.md#check-the-files-your-agent-reads) with `--orchestration`. A `PASS` can still include low or informational findings.

Still seeing the wrong tool called? [Check the description against a real result](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/guide.md#when-the-wrong-tool-passes).

## Put it in CI

[Check a whole repository without editing paths](https://github.com/hermes-labs-ai/lintlang/blob/main/examples/github-discovery-advisory.yml). Save it as `.github/workflows/lintlang.yml`. [See what the counts mean](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/github.md#check-a-repository-without-choosing-paths).

[Add a read-only pull request check for one skill](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/github.md#check-one-skill). Review findings before you [set a failure threshold](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/guide.md#put-it-in-ci).

[Character.AI’s Larch](https://github.com/character-ai/larch/blob/21d2c3ed5aef5fdde5c550a7d1788e8e680693dc/.github/workflows/ci.yaml#L346-L347) uses LintLang to flag high and critical findings in its agents and skills.

## Documentation

[Install the CLI](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/guide.md#quickstart) · [Guide](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/guide.md) · [Rules](https://lintlang.ai/rules) · [Integrations](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/integrations.md) · [Technical reference](https://lintlang.ai/llms-full.txt)

[Research](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/research.md) · [Changelog](https://github.com/hermes-labs-ai/lintlang/blob/main/CHANGELOG.md) · [简体中文](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/zh-CN/README.md) · [Русский](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/ru/README.md) · [Português (Brasil)](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/pt-BR/README.md)

<a name="install-the-codex-skill"></a>
[Install the Codex skill](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/guide.md#install-the-codex-skill) · [Install the Pi skill](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/guide.md#install-the-pi-skill)

[![CI](https://github.com/hermes-labs-ai/lintlang/actions/workflows/ci.yml/badge.svg)](https://github.com/hermes-labs-ai/lintlang/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/lintlang)](https://pypi.org/project/lintlang/)
[![Monthly LintLang PyPI downloads](https://img.shields.io/pypi/dm/lintlang)](https://pypistats.org/packages/lintlang)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/hermes-labs-ai/lintlang/badge)](https://scorecard.dev/viewer/?uri=github.com/hermes-labs-ai/lintlang)

## Project support

[Vultr](https://discover.vultr.com/open-source-credits) is a Cloud Infrastructure Partner of LintLang.

<a href="https://discover.vultr.com/open-source-credits"><img src="https://raw.githubusercontent.com/hermes-labs-ai/lintlang/main/assets/vultr.svg" alt="Vultr" height="28"></a>

[Transglot](https://transglot.ai/oss) provides our documentation workspace. The badge counts target languages.

[![LintLang documentation target languages on Transglot](https://api.transglot.ai/badge/lintlang/lintlang-documentation.svg)](https://transglot.ai/oss)

<a href="https://latchkey.dev/open-source?utm_source=oss-badge">
  <img src="https://raw.githubusercontent.com/latchkey-dev/badges/main/latchkey-open-source-badge.png" alt="Latchkey Open Source Program" height="28">
</a>

LintLang is supported by [Harper’s Open Source Maintainer Program](https://harper.fast/).

## Contributing

[Report a false positive or contribute](https://github.com/hermes-labs-ai/lintlang/blob/main/CONTRIBUTING.md) · [Security policy](https://github.com/hermes-labs-ai/lintlang/blob/main/SECURITY.md) · [Apache 2.0](https://github.com/hermes-labs-ai/lintlang/blob/main/LICENSE)

Built and maintained by [Hermes Labs](https://hermes-labs.ai/), a [GitHub Technology Partner](https://hermes-labs.ai/about#infrastructure). [LintLang on GitHub Marketplace](https://github.com/marketplace/actions/lintlang-agent-config-linter)
