# Check a shared Rulesync skill before generation

[Rulesync](https://rulesync.dyoshikawa.com/) generates agent files from a
shared source. Run LintLang against the authored skills in
`.rulesync/skills/` before generating them. A finding then points to the
source to edit, even when several targets use the same generated file.

## Try it in an empty directory

Install [Rulesync v47.0.0](https://github.com/dyoshikawa/rulesync/releases/tag/v47.0.0)
and [uv](https://docs.astral.sh/uv/getting-started/installation/). Put
`rulesync` and `uvx` on your PATH. In a disposable directory, create this
configuration and sample skill:

```sh
rulesync --version
uvx --from lintlang==0.10.0 lintlang --version
mkdir -p .rulesync/skills/retry-task
cat > rulesync.jsonc <<'EOF'
{
  "$schema": "https://github.com/dyoshikawa/rulesync/releases/latest/download/config-schema.json",
  "targets": ["claudecode", "codexcli", "factorydroid", "kimi-code", "kiro-cli", "kiro-ide", "qwencode", "zed"],
  "features": ["skills"]
}
EOF
cat > .rulesync/skills/retry-task/SKILL.md <<'EOF'
---
name: retry-task
description: Use when a local fixture validation fails.
---

Retry until it succeeds.
EOF
```

For this comparison, generate the sample before checking its source:

```sh
rulesync doctor --strict
rulesync generate
rulesync generate --check
uvx --from lintlang==0.10.0 lintlang scan --discover .rulesync/skills
```

The `$schema` URL is the editor hint that Rulesync 47.0.0's strict doctor
expects. The commands here use the installed v47.0.0 release.

Rulesync accepts the configuration and writes six distinct skill files
for the eight configured targets. Kiro CLI and IDE share `.kiro/skills`,
and Codex and Zed share `.agents/skills`. The freshness check reports
that the generated files are up to date. LintLang reports one critical H2
finding on the source skill's unbounded retry. This advisory scan exits
zero. Appending `--fail-on fail` makes the same scan exit 1.

Replace the last line of the source skill with this instruction:

```text
Retry at most twice. Stop and report the failure after the second attempt.
```

Then run:

```sh
uvx --from lintlang==0.10.0 lintlang scan --discover .rulesync/skills --fail-on fail
rulesync generate
rulesync generate --check
```

The scan passes and regeneration updates the configured targets. LintLang
makes no network or model calls during the scan. The first `uvx` call can
download the pinned package.

## Keep the check in your workflow

Run this command from the Rulesync project root in your existing CI job
when canonical skills change. Its scope is regular `SKILL.md` files in
the default `.rulesync/skills/` directory. The exclude pattern keeps skills
that Rulesync downloads into `.curated` out of the authored-source gate.
To review a downloaded skill, scan its file explicitly in a separate run.

```sh
uvx --from lintlang==0.10.0 lintlang scan \
  --discover .rulesync/skills --exclude '**/.curated/**'
```

Start advisory so the team can review existing findings. Add
`--fail-on fail` when the team wants high and critical findings to block
CI. Keep `rulesync doctor --strict` for Rulesync configuration and
target diagnostics. In projects that commit the generated files, use
`rulesync generate --check` before generation to catch stale copies.
When CI generates those files itself, run LintLang first so a failing
gate stops generation.

Rulesync can also copy symlinked skills and supporting files. LintLang
discovery skips symlink targets and does not select generic Markdown
such as `reference.md`. If a project deliberately uses linked skills,
additional source directories, or supporting instructions, pass their
reviewed real source paths explicitly. For example, a checked-in
instruction reference can be included alongside the discovered skills:

```sh
uvx --from lintlang==0.10.0 lintlang scan \
  .rulesync/skills/retry-task/reference.md \
  --discover .rulesync/skills --exclude '**/.curated/**'
```

If Rulesync reports stale output after a repair, run `rulesync generate`
with the same target configuration and check it again. If strict doctor
reports a schema or target warning, fix the configuration before
regenerating. The Qwen Code target uses the ID `qwencode`. If LintLang
reports an input error, verify the job's working directory and inspect
the reported source path.

These checks cover static instructions and generated file freshness. Test
actual skill loading and agent behavior in the target host where needed.
