# Check skill buffers in Neovim with EFM

Open a local `SKILL.md` in Neovim to see LintLang findings. The check reruns on
edits and saves, including changes you have yet to write to disk.

## Install

Use Neovim 0.11 or later on macOS or Linux. Install
[EFM Language Server](https://github.com/mattn/efm-langserver#installation),
`jq`, and LintLang 0.10.0. All three commands must be on Neovim's `PATH`.

```sh
uv tool install 'lintlang==0.10.0'
```

From this directory, copy both files to your Neovim configuration. Use
`:echo stdpath('config')` to find the destination if you customize it.

```sh
nvim_config="${XDG_CONFIG_HOME:-$HOME/.config}/nvim"
mkdir -p "$nvim_config/lua"
cp -i lintlang.lua "$nvim_config/lua/lintlang_efm.lua"
cp -i efm.yaml "$nvim_config/lintlang-efm.yaml"
```

Add `require('lintlang_efm')` to your `init.lua`, then restart Neovim. The
dedicated client reads `lintlang-efm.yaml`, so it can coexist with your usual EFM
configuration. It starts in each skill's own directory and attaches only to
local Markdown buffers named `SKILL.md`.

## Verify the first scan and the repair

Create a `demo-skill/SKILL.md` and open it in Neovim.

```markdown
---
name: demo-skill
description: Use when the user asks whether a build completed.
---

# Check the build

Retry until success.
```

LintLang should show `H2` on the last line. Put the cursor there and run
`:lua vim.diagnostic.open_float()` to read the message. Change the sentence to
`Retry at most twice, then report the failure.` and wait for the diagnostic to
clear before saving. Open a `README.md` in the same directory to check that the
dedicated client stays idle there.

If no diagnostics appear, run `:checkhealth vim.lsp` and look for
`lintlang_skill_efm`. Inside Neovim, `:echo executable('efm-langserver')`,
`:echo executable('lintlang')`, and `:echo executable('jq')` should each return
`1`. Check `:echo &filetype` for `markdown` and verify that `lintlang-efm.yaml`
is in the directory shown by `:echo stdpath('config')`.

To disable this setup, remove `require('lintlang_efm')` from `init.lua` and
restart Neovim.
