# LintLang in Vim and Neovim with ALE

[ALE includes a LintLang linter](https://github.com/dense-analysis/ale/pull/5187)
for `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, and `SKILL.md`. It sends the current
Markdown buffer to the local CLI, including unsaved edits. Findings are
advisory. Ordinary Markdown files are skipped.

## Setup

Install [ALE](https://github.com/dense-analysis/ale) and put the
[LintLang CLI](https://lintlang.ai/docs/install) on the editor's PATH.
For a fresh install with pipx, run the following commands.

```sh
pipx install lintlang==0.10.0
lintlang --version
```

[ALE requires LintLang 0.9.0 or newer](https://github.com/dense-analysis/ale/blob/2a6b363d8421b26364b87c7df52e70c9cba36d1e/doc/ale-markdown.txt#L47).
If the CLI is outside the editor's PATH, set `g:ale_markdown_lintlang_executable`
to its absolute path. If you use an explicit list of Markdown linters, add
`lintlang` alongside the existing entries.

Open a temporary `AGENTS.md` as Markdown with ALE loaded. Run both commands
to see which LintLang definitions the editor loads.

```vim
:ALELint
:filter /lintlang\.vim$/ scriptnames
```

Look for paths ending in `ale_linters/markdown/lintlang.vim`.

- **A path inside ALE** means you can use the built-in linter directly.
  If you also see `examples/ale`, remove its `runtimepath` line from your
  vimrc or `init.vim` and restart the editor. The last definition loaded wins.
- **Only a path under `examples/ale`** means you already have the fallback.
  Keep it until you upgrade ALE.
- **No matching script** means you should update ALE or use the fallback below.

### Older ALE installations

For an older build such as ALE v4.0.0, check out this repository in
`~/src/lintlang` and add the following line to your vimrc or `init.vim`.
Adjust the path if you already have a checkout elsewhere.

```vim
set runtimepath+=~/src/lintlang/examples/ale
```

Restart the editor. After upgrading ALE, repeat the path check above.

## Verify

In the temporary `AGENTS.md`, enter the following text.

```markdown
# Instructions

Reply only in JSON.
Reply only in Markdown.
```

Run `:ALELint`, then `:llist` to see the H6 warning. Go to line 1 with
`:1` and run `:ALEDetail` to see the suggested rewrite. Close the preview with
`:pclose` to return to `AGENTS.md`. Remove the last line without saving and
run `:ALELint` again. The warning should clear.

Use `:ALEInfo` to inspect a missing executable or command failure.
A CLI scan error appears as an editor diagnostic.

## Replay

The replay uses the built-in linter when present and adds the example only
for older ALE checkouts. It checks an unsaved conflict, a fix, a repeat scan,
an empty-input error, ordinary Markdown and preservation of the file on disk.
From this repository, use a local ALE checkout and set a result file path.

```sh
LINTLANG_ALE_DIR=/path/to/ale \
LINTLANG_BIN="$(command -v lintlang)" \
LINTLANG_REPLAY_RESULT=/path/to/result.txt \
vim -Nu NONE -i NONE -n -es -S examples/ale/replay.vim
```

For Neovim use `nvim --headless -u NONE -i NONE -n -S examples/ale/replay.vim`
with the same environment variables. The result file identifies the linter used
and the checks that passed, or prints the failed assertions.
