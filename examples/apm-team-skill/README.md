# Share the LintLang skill with APM

Use [Microsoft Agent Package Manager](https://microsoft.github.io/apm/) to pin
one LintLang skill for a project using Codex and Claude Code.

Copy [apm.yml](apm.yml) and [apm.lock.yaml](apm.lock.yaml) to the root of a new
consumer repository. Run this from that root with APM 0.39.4.

```sh
apm install --frozen
```

APM writes the same pinned skill and license to `.agents/skills/lintlang/` and
`.claude/skills/lintlang/`. Commit the manifest and lockfile so teammates can
restore the same files in a fresh checkout.

If you already use APM, add the dependency from your project root. Review the
resulting manifest and lockfile together before committing.

```sh
apm install 'hermes-labs-ai/lintlang/skills/lintlang#d2838251ab74444cdc2913838f40809c3addd445'
```

Ask your agent to use the LintLang skill on an instruction file. To run the
scanner directly, replace `AGENTS.md` with the file you want to check.

```sh
uvx --from lintlang==0.9.0 lintlang scan --format json -- AGENTS.md
```
