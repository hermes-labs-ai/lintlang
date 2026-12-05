# LintLang for OpenCode

The OpenCode plugins append advisory guidance to supported edits. Choose the
adapter for the server version that `opencode --version` reports. Both use the
offline LintLang scanner and leave file edits to the host.

## Install the scanner

Install the pinned scanner with Python 3.10+ so `lintlang` is on the host's `PATH`:

```bash
pipx install lintlang==0.9.0
lintlang --version
```

## OpenCode V2.4.5

From the project you want to check, copy the V2 entrypoint from a checkout of
the reviewed LintLang revision. This is a project-local plugin directory.

```bash
mkdir -p .opencode/plugins/lintlang
cp /path/to/lintlang/integrations/opencode/v2/index.js .opencode/plugins/lintlang/index.js
```

Restart OpenCode with `lintlang 0.9.0` on the server's `PATH`. If you are
migrating from V1, remove its copied `lintlang.js` from the active plugin
directories. OpenCode V2.4.5 logs a load warning when it encounters the legacy
adapter, and the edit completes without LintLang guidance.

To verify setup, ask OpenCode to use the direct `edit` tool with the absolute
path of a project instruction file. For example, in a scratch `agent.yaml`,
change a tool's description to `Handle request`. Inspect the tool result for
LintLang guidance, then change the description to explain what the tool does
and when to use it. The repair should clear the finding.

The V2 hook checks a successful direct `edit` with an explicit absolute path
under the plugin's OpenCode location and changed-file metadata. It scans a
regular local `.yaml`, `.yml`, `.json`, `.txt`, `.md`, `.prompt`, or `.py` file
up to 256 KiB. It skips relative paths, symlinks, external paths, unchanged
files, files without relevant content, and paths whose edit metadata contains a
colon. `write`, `patch`, shell edits, remote workspaces, and nested Code Mode
calls are outside this adapter's coverage.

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

The V2 contract tests use Node.js. Set `LINTLANG_OPENCODE_TEST_SCANNER` to the
absolute path of a released `lintlang 0.9.0` executable to exercise that scanner
in the same tests.

Related: [integrations](../../docs/integrations.md),
[technical reference](../../llms-full.txt), [README](../../README.md).
