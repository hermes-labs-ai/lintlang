# Check an npm skill after `skills sync`

Run this check when an npm dependency supplies a skill that your project loads
from `.agents/skills`. It uses `skills-lock.json` to verify the package name,
installed version, and skill path before running LintLang. For a linked skill,
it checks the link destination. For a copied skill, it checks that the installed
package and the agent's copy contain the same bytes.

`lintlang scan --discover .` skips linked directories. If you already know
which file you want to inspect, name it directly with
`lintlang scan -- .agents/skills/agent-browser/SKILL.md`. Use the checker when
you also need to verify which package and version the file came from. For
example, after a dependency update, a copy made with `skills sync --copy` can
still pass a direct scan while the installed package contains a new regression.

## First use

Save [check.py](check.py) as `scripts/check-synced-skill.py` in your npm project.
Run these commands from the project root on macOS or Linux with Node.js 22.20
or newer, npm, and uv. This installs the versions used in the example and
syncs the local npm skills to Codex's shared skill directory. If the project
already runs `skills sync`, use its existing install and sync commands.

```bash
npm install --save-dev --save-exact --ignore-scripts skills@1.10.1 agent-browser@0.45.0
DISABLE_TELEMETRY=1 npm exec --offline -- skills sync --agent codex --yes --no-remote --no-config
uv run --no-project --with 'lintlang==0.10.0' python -I scripts/check-synced-skill.py agent-browser agent-browser
```

The first `agent-browser` names the skill. The second names the direct npm
dependency that provides it. The report names `.agents/skills/agent-browser/SKILL.md`.
The check uses the local `node_modules` layout, the v2 Skills lock, and the shared directory written by
[`skills sync`](https://github.com/vercel-labs/skills/blob/main/docs/commands.md#skills-sync).
Use a package installed as an ordinary directory. Workspace packages linked
out of `node_modules` need a separate source check. The checker reads one
`SKILL.md` and hands it to LintLang. It never runs the skill or its package
scripts.

## Repeat after dependency changes

Save the command as a script in your existing `package.json`.

```json
{
  "scripts": {
    "lint:agent-browser": "uv run --no-project --with lintlang==0.10.0 python -I scripts/check-synced-skill.py agent-browser agent-browser"
  }
}
```

Run `npm run lint:agent-browser` after your usual dependency install and sync.
Run it at the same point in CI if that job already installs and syncs these
skills. An exit of 2 from the checker means the lock, installed dependency, or
synced skill failed verification. After a dependency update, resync with the
same options and rerun the check. The checker always enforces source agreement.
Findings are advisory by default. To enforce LintLang's structural verdict,
append `--fail-on review` to the command in `package.json` after reviewing the
first report.

The check reads standalone skill text from the selected package. Use the
[source authoring checks](../../docs/integrations.md#skill-authoring) for a skill
you maintain, including separate checks for its supporting files.
