# LintLang in Vim and Neovim with ALE

This example uses [ALE](https://github.com/dense-analysis/ale) to show
LintLang findings while you edit `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, or
`SKILL.md`. It passes the current Markdown buffer to the local CLI. You can
check a change before saving it.

## Setup

Install ALE and [LintLang 0.9.0](https://github.com/hermes-labs-ai/lintlang/releases/tag/v0.9.0).
Add this example directory to your Vim or Neovim runtime path. For example,
with a checkout in `~/src/lintlang`, add this to your vimrc or `init.vim`:

```vim
set runtimepath+=~/src/lintlang/examples/ale
```

If ALE runs only an explicit list of Markdown linters, add `lintlang` to that
list and keep its existing entries. If the executable is outside the editor's
PATH, set `g:ale_markdown_lintlang_executable` to its absolute path.

Open a supported Markdown instruction file and run `:ALELint`. For a quick
check, put both `Reply only in JSON.` and `Reply only in Markdown.` under
`# Instructions` in a temporary `AGENTS.md`. The location list shows H6.
Remove one instruction and run `:ALELint` again to clear it. Use
`:ALEDetail` for the suggested rewrite and `:ALEInfo` to inspect a missing
executable or command failure.

The example leaves other ALE linters in place. It skips ordinary Markdown,
does no automatic edits, and does not apply a CI threshold. A CLI scan error
appears as an editor diagnostic.

## Replay

The replay creates its own temporary inputs. It checks an unsaved conflict,
the cleared finding after a fix, an empty-input error, ordinary Markdown
and preservation of the file on disk. Given a local ALE checkout:

```sh
LINTLANG_ALE_DIR=/path/to/ale \
LINTLANG_BIN="$(command -v lintlang)" \
LINTLANG_REPLAY_RESULT=/path/to/result.txt \
vim -Nu NONE -i NONE -n -es -S examples/ale/replay.vim
```

For Neovim use `nvim --headless -u NONE -i NONE -n -S examples/ale/replay.vim`
with the same environment variables. The result file lists the checks that
passed or prints the failed assertions.
