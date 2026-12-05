# LintLang for OpenCode

The OpenCode plugins append advisory guidance to supported edits. Choose the
adapter for the server version that `opencode --version` reports. OpenCode 2.4.5
uses [the project-local V2 plugin](#opencode-v245). The legacy `lintlang.js`
loader is for [OpenCode 1.18.27](#opencode-v11827). Both use the offline LintLang
scanner and leave file edits to the host.

## Install the scanner

Install the pinned scanner with Python 3.10+ so `lintlang` is on the host's `PATH`:

```bash
pipx install lintlang==0.9.0
lintlang --version
```

## OpenCode V2.4.5

This project-local adapter was verified with OpenCode 2.4.5 on macOS and the
released LintLang 0.9.0 scanner. From the root of the project you want to check,
run the [pinned installer](https://lintlang.ai/integrations/opencode#install-the-opencode-v2-lintlang-plugin).
It leaves any existing plugin file or symlink at the destination in place.

```bash
plugin=.opencode/plugins/lintlang/index.js
mkdir -p .opencode/plugins/lintlang
test ! -e "$plugin" && test ! -L "$plugin" &&
  curl --fail --show-error --location --remove-on-error \
    https://raw.githubusercontent.com/hermes-labs-ai/lintlang/57010061ef61446b084e3e08d6d135dd95144bc7/integrations/opencode/v2/index.js \
    --output "$plugin"
```

Restart OpenCode with `lintlang 0.9.0` on the server's `PATH`. If you are
migrating from V1, remove its copied `lintlang.js` from the active plugin
directories. OpenCode V2.4.5 logs a load warning when it encounters the legacy
adapter, and the edit completes without LintLang guidance.

Follow the [finding and correction example](https://lintlang.ai/integrations/opencode#verify-a-finding-and-correction-in-opencode-v2)
in a scratch project. Ask OpenCode to use direct `edit` with the absolute path of
`ticket-lookup/SKILL.md` and change `name: ticket-lookup` to `name: different-name`.
The result should show `[MEDIUM H1.9]`. Use the same tool and path to restore
`name: ticket-lookup` and confirm the guidance clears.

The V2 hook checks a successful direct `edit` of an existing file with an explicit
absolute path under the plugin's OpenCode location and changed-file metadata. It
scans a regular local `.yaml`, `.yml`, `.json`, `.txt`, `.md`, `.prompt`, or `.py`
file up to 256 KiB. It skips relative paths, symlinks, external paths, unchanged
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
