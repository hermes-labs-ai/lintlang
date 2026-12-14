# LintLang in Sublime Text

Use [SublimeLinter](https://www.sublimelinter.com/en/stable/installation.html)
to see LintLang findings while editing a named `AGENTS.md`, `CLAUDE.md`,
`GEMINI.md`, or `SKILL.md` in Markdown syntax. The adapter sends the current
buffer and its filename to the local CLI without saving the file.
Verified with Sublime Text build 4215 and SublimeLinter 4.30.0.

1. Install SublimeLinter with Package Control and install
   [LintLang 0.10.0](https://github.com/hermes-labs-ai/lintlang/releases/tag/v0.10.0).
   For example, run `uv tool install lintlang==0.10.0`.
2. In Sublime Text, run **Preferences: Browse Packages** and copy the
   `SublimeLinter-contrib-lintlang` folder from this example into that directory.
3. Open a temporary `AGENTS.md` and add `Retry until success.` under
   `# Instructions`. Run **SublimeLinter: Lint This View**, then
   **SublimeLinter: Open diagnostics panel** to see H2. Replace the line
   with `Retry at most twice, then report the error.` and lint again. The
   finding clears.

SublimeLinter's background mode checks eligible buffers after edits. Its
load/save modes can check when files open or save. High and critical findings
appear as errors in the editor. Other findings appear as warnings.

If Sublime Text cannot find the CLI, set its absolute path in **Preferences:
SublimeLinter Settings** under `linters.lintlang.executable`. Run
`lintlang --version` in a terminal to confirm your installation.
