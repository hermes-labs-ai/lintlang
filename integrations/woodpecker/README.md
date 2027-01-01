# LintLang for Woodpecker CI

Catch broken agent instructions in files such as `AGENTS.md` and `SKILL.md`
before a change merges. The scan makes no model calls and leaves your checkout
unchanged.

**Ready to add it? [Copy the pinned pipeline step](https://lintlang.ai/integrations/woodpecker).**

## Check your repository before CI

From your repository root, run the plugin's scan with
[uv](https://docs.astral.sh/uv/) and Python 3.10+:

```bash
uvx --isolated --with PyYAML==6.0.3 lintlang@0.10.0 scan --discover . --fail-on review
```

This previews the published 0.10.0 catalog image. Building the
[Dockerfile](Dockerfile) from this checkout instead installs LintLang
1.0.1 with the same YAML parser. Both use the same scan arguments.
`--isolated` keeps the check separate from any LintLang already installed through
uv. The first run may download packages.

`PASS` exits 0. `REVIEW`, `FAIL` and scan errors exit nonzero, as they do in
the pipeline. Rerun the same command after fixing your instructions.

## See it catch a problem

This example writes no files. It scans a skill with an empty description:

```bash
printf '%s\n' '---' 'name: release-notes' 'description:' '---' '# Release notes' |
  uvx --isolated --with PyYAML==6.0.3 lintlang@0.10.0 \
    scan - --stdin-filename release-notes/SKILL.md --fail-on review
```

Expect `FAIL — 1 HIGH`, rule [H1.1](https://lintlang.ai/rules/h1.1) on line 3
and exit 1. An agent would have no description to tell it when to load the skill.

Change `'description:'` to
`'description: Summarize release notes when a new version is tagged.'` and run
it again. Expect `PASS — 0 findings` and exit 0.

## If the step fails

- **`REVIEW` or `FAIL`:** open the file and line in the step log, apply the
  suggestion after `→`, then rerun the local check before you push.
- **`No files were inspected`:** the checkout has no supported agent files. Add
  one, or remove the step from this repository.
- **Passes locally, fails in CI:** check that you used the pinned command above
  and that your working tree matches the pushed commit. To reproduce the
  container environment, run the released image with the Docker command in the
  [setup guide](https://lintlang.ai/integrations/woodpecker).

A `PASS` covers LintLang's static checks. It does not predict how an agent will
behave.

[Woodpecker catalog entry](https://woodpecker-ci.org/plugins/lintlang) ·
[catalog source](docs.md) · [image source](Dockerfile) ·
[all LintLang docs](https://lintlang.ai/docs)
