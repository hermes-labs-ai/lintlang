# Compare two instruction files in DAMAR

Use this optional workspace skill when a project has two sets of agent instructions.
For example, one might say “Always ask before sending email” and the other
“Never ask before sending email.” Both files can pass when scanned separately.

## Set up one workspace

1. In a trusted workspace, check whether `.damar/skills/lintlang-compact`
   already exists. If it does, stop and preserve the existing skill. Otherwise
   create that directory and copy [the compact skill](skills/lintlang-compact/SKILL.md)
   into it as `SKILL.md`.
2. Check that `lintlang --version` reports `lintlang 0.10.0`, or use the
   pinned `uvx` fallback in the skill. The first fetch may require a network
   connection. A scan needs neither network access nor a model. The example
   deliberately pins this version for reproducibility, even on systems with a
   newer CLI. Keep the pin until both comparison commands have been checked
   against a replacement release.
3. Search for `lintlang-compact` with `skill_search`. Use `skill_load` with
   that exact name and check that the source is `workspace` and the last
   sentence ends with “follow the instructions.” The workspace reader takes
   up to 64 matching folders. If the entry is missing or incomplete, use
   the command below directly.

The separate name preserves the [bundled lintlang-audit skill](https://github.com/wises-tech/Damar/blob/ac2577fbba7a1f4043c88be267569589c1cf786d/apps/desktop/skills/lintlang-audit/SKILL.md),
which specifies LintLang 0.8.0 at that revision. Remove only your new
workspace copy to undo the setup.

## Try a comparison

In a scratch directory, create `AGENTS.md` and `CLAUDE.md`. Start each
with `# Instructions`, a blank line and one of the two sentences above,
including its final period. Ask DAMAR to use `lintlang-compact` to check
these files for conflicts, or run the comparison directly.

```sh
lintlang scan --format json --orchestration -- "AGENTS.md" "CLAUDE.md"
```

With 0.10.0 the pair produces one `O1` finding and a `REVIEW` verdict
on one file. The other file shows `PASS`. The advisory exit code is zero.
Without `--orchestration`, both files show `PASS`. Check the location on
the finding before deciding which instruction to change.

## Compatibility

At [DAMAR ac2577f](https://github.com/wises-tech/Damar/tree/ac2577fbba7a1f4043c88be267569589c1cf786d),
the [workspace reader](https://github.com/wises-tech/Damar/blob/ac2577fbba7a1f4043c88be267569589c1cf786d/apps/desktop/src/core-host/core-settings.cjs)
reads at most 16,384 UTF-16 units before parsing. It keeps 4,000 units of
the trimmed body and 200 of the description.
The [catalog](https://github.com/wises-tech/Damar/blob/ac2577fbba7a1f4043c88be267569589c1cf786d/apps/desktop/src/core-host/skill-catalog.cjs)
loads a workspace skill before a same-named built-in. The compact version
fits both limits. The check used the catalog and the workspace parsing
functions in isolation. Windows desktop operation and model selection
remain untested.
