# LintLang for OpenCode

The OpenCode plugins append advisory guidance after supported file changes.
Choose the adapter for the server version that `opencode --version` reports.
OpenCode 2.4.5 uses [the project-local V2 plugin](#opencode-v245). The legacy
`lintlang.js` loader is for [OpenCode 1.18.27](#opencode-v11827). Both use the
offline LintLang scanner and leave file edits to the host.

## Install the scanner

Both adapters in this checkout accept stable three-part scanner versions
from `0.9.0` through `1.x`. They reject prereleases, local build identifiers
and other major versions before sending a scan request. Unexpected scan
responses produce a diagnostic. The example pins one release for
reproducibility. Install with Python 3.10+ on the host's `PATH`:

```bash
pipx install lintlang==0.10.0
lintlang --version
```

## A Claude-compatible skill is missing

OpenCode 2.5.1 can silently skip a skill when its YAML `description` is a
list, such as `[not, a, string]`. Check the exact file from your project
root. [OpenCode issue #66970](https://github.com/anomalyco/opencode/issues/66970)

```sh
lintlang scan --fail-on fail -- .claude/skills/repro/SKILL.md
```

Use your skill's path. LintLang 0.10.0 reports HIGH `H1.1` on the invalid
description and exits 1. Replace the list with one string that says when to
use the skill, then rerun the scan. After it passes, recheck `/skills` in
OpenCode or run this command from your project root and look for the skill's
ID in `data`:

```sh
opencode api --param "location[directory]=$PWD" skill.list
```

If the skill is still missing, confirm that OpenCode loads its
Claude-compatible directory. Repeat the file check after editing the
front matter.

## OpenCode V2.4.5

For LintLang 0.10.0, use [the V2 adapter in this checkout](v2/index.js).
From the repository root, start with an empty scratch project and copy the
adapter into it. These commands stop if the plugin directory already exists.

```sh
project=$(mktemp -d) &&
  mkdir -p "$project/.opencode/plugins" &&
  mkdir "$project/.opencode/plugins/lintlang" &&
  cp integrations/opencode/v2/index.js "$project/.opencode/plugins/lintlang/index.js" &&
  cd "$project"
```

Restart OpenCode with `lintlang 0.10.0` on the server's `PATH`. If you are
migrating from V1, remove its copied `lintlang.js` from the active plugin
directories. OpenCode V2.4.5 logs a load warning when it encounters the legacy
adapter, and the edit completes without LintLang guidance.

Use the [published walkthrough](https://lintlang.ai/integrations/opencode#verify-a-finding-and-correction-in-opencode-v2)
to check the adapter installed from the site.

Earlier copies of the adapter may require an exact scanner version. If you
use the site installer, follow its own version instructions.

To verify creation with the adapter from this checkout, use direct `write`
with the absolute path to a new `ticket-lookup/SKILL.md` in a scratch project.
Give it this content:

```markdown
---
name: different-name
description: Look up an existing ticket by its ID when the user asks for its current status.
---

# Ticket lookup
```

The result should show `[MEDIUM H1.9]`. Use direct `edit` with the same path to
change `name: different-name` to `name: ticket-lookup` and confirm the guidance
clears.

The V2 adapter in this checkout checks two successful direct tools. Use an
absolute path under the plugin's OpenCode location for either tool.

- `edit` checks an existing file when OpenCode reports changed-file metadata.
- `write` checks a newly created file when OpenCode's creation result identifies
  the same path relative to the plugin location and the file still contains the
  exact UTF-8 bytes supplied to the tool. It skips overwrites and creations
  whose bytes changed during formatting or another operation.

The hook scans regular local `.yaml`, `.yml`, `.json`, `.txt`, `.md`,
`.prompt`, and `.py` files up to 256 KiB. Relative paths, symlinks, external paths,
unchanged edits, and resources containing a colon are skipped. A supported file
without relevant content can be scanned and produces no guidance. `patch`,
shell edits, remote workspaces, and nested Code Mode calls are outside this
adapter's coverage.

Guidance lists up to eight rule IDs with severity and line number when
available. It can include fixed repair wording. Source excerpts, tool input,
patches, and raw scanner errors are kept out of the added guidance. Use
`lintlang scan -- <file>` locally for complete diagnostics.

To remove the V2 plugin, delete the copied
`.opencode/plugins/lintlang/index.js` and restart OpenCode.

## OpenCode V1.18.27

Copy [`lintlang.js`](lintlang.js) into `.opencode/plugins/` (project-local) or
`~/.config/opencode/plugins/` (global). Start OpenCode in the project as usual.

OpenCode `1.18.27` was checked against the published
`@opencode-ai/plugin@1.18.27` type declarations: `tool.execute.after` receives
tool name/args and output metadata. `file.edited` is absent from that declaration,
so this adapter does not claim to support it. This evidence is distinct from a
live-host compatibility run. Newer releases can expose a different event API.

For your installed host, separately confirm a successful supported edit with an
explicit changed path and inspect its result for expected guidance. Do not infer
coverage of every edit tool from a version string or the repository tests alone.

The V1 adapter handles `edit`, `multiedit`, `patch`, `write`, and `apply_patch` when
the post-tool args or metadata identify an explicit `filePath`, `file_path`,
`path`, `file`, or `files` entry. It scans `.yaml`, `.yml`, `.json`, `.txt`,
`.md`, `.prompt`, and `.py`, returning at most eight findings and omitting raw
evidence. Tools without an explicit path, such as a patch whose target is only
embedded in patch text, are skipped: this contract supplies no reliable changed-
file list for that case.

A clean or unsupported input produces no repair guidance. Diagnostics can still
contain source-derived text; the host's provider/network activity is separate
from LintLang's offline scan. Use a separate explicit CI gate for enforcement.

To remove the V1 plugin, delete the copied `lintlang.js` from the project
or global plugin directory where you installed it, then restart the host. Leave
unrelated plugins intact.

## Repository tests

```bash
python -m pytest -q tests/test_opencode_plugin.py
```

The adapter contract tests use Node.js. Set `LINTLANG_OPENCODE_TEST_SCANNER` to the
absolute path of a released `lintlang 0.10.0` executable to exercise that scanner
in the same tests.

Related: [integrations](../../docs/integrations.md),
[technical reference](../../llms-full.txt), [README](../../README.md).
