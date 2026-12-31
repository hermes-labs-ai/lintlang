# LintLang for VS Code

Check `AGENTS.md`, `CLAUDE.md`, `SKILL.md` and other agent instructions
before you commit. Run **LintLang: Scan Active Instruction File** to see
warnings in the editor and the Problems panel, including on unsaved edits.
For example, LintLang flags a request for both JSON and Markdown on one line.

[Hermes Labs](https://hermes-labs.ai/) builds [LintLang](https://lintlang.ai/).
The extension runs the local CLI on one named file at a time in a trusted
workspace. Editing clears the previous findings. Run the command again
to check your changes.

## Setup

Install `hermes-labs-ai.lintlang` from the
[VS Code Marketplace](https://marketplace.visualstudio.com/items?itemName=hermes-labs-ai.lintlang)
or [Open VSX](https://open-vsx.org/extension/hermes-labs-ai/lintlang).
The extension requires VS Code 1.96 or later and a separate CLI installation.
Extension 0.9.5 supports LintLang 0.9.0, 0.9.1 and stable releases
that declare editor protocol 1. For a new installation, use
[LintLang 1.0.1](https://pypi.org/project/lintlang/1.0.1/). It supports
Kiro project steering and legacy `.windsurfrules` in the editor.

In a new folder you control, create a dedicated environment with CPython
3.10 or later. Keep this folder while the extension uses its Python.

**macOS or Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install lintlang==1.0.1
.venv/bin/python -I -m lintlang --version
.venv/bin/python -c "import sys; print(sys.executable)"
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install lintlang==1.0.1
.\.venv\Scripts\python.exe -I -m lintlang --version
.\.venv\Scripts\python.exe -c "import sys; print(sys.executable)"
```

Open **Settings** in VS Code, choose **User**, and search for
`lintlang.pythonPath`. Paste the absolute path printed by the last command.
Keep the `.venv` portion even if the executable is a symlink. The extension
uses the user setting even when a workspace defines its own settings.

## Try one scan

Open your new local folder in VS Code as a trusted workspace. Save a file
named `AGENTS.md` with this line.

```markdown
Return the result as JSON and Markdown.
```

With that file active, open the Command Palette and run
**LintLang: Scan Active Instruction File**. In **Problems**, look for one
[H6 warning about multiple output formats](https://lintlang.ai/rules/h6)
on line 1.

Replace the line with `Return the result as JSON.` and run the command
again before saving. Editing clears the previous warning. The new scan
confirms the result with “LintLang found no issues in the active instruction file.”

## If the editor reports an unsupported file

Save untitled buffers under a supported name. Ordinary Markdown files are
outside the scanner's discovery rules. Other supported inputs include
`GEMINI.md`, `.github/copilot-instructions.md` and Cursor `.mdc` rules.
With CLI 0.10.0 or later you can also scan `.claude/agents/*.md` subagents with a
name and description in YAML front matter, including unsaved changes.

Use the Python from `lintlang.pythonPath` with `-I -m lintlang --version`.
If it reports 0.9.0 or 0.9.1, run that Python with
`-m pip install lintlang==1.0.1`. Reopen your `.kiro/steering/` Markdown file or
`.windsurfrules` and try **LintLang: Scan Active Instruction File** again.

LintLang 1.0 scans a Codex `AGENTS.override.md` file in the editor. With 0.10.0, save the file and
[run the CLI on its explicit path](https://github.com/hermes-labs-ai/lintlang/blob/main/docs/codex-instruction-overrides.md#scan-an-override-with-lintlang-0100).

## How it runs

The extension starts the configured Python only when you run the command. It sends
the buffer over standard input and uses the installed scanner and SARIF
formatter. When the scanner can inspect only part of a file, Problems shows
an `LL_PARTIAL_INSPECTION` warning alongside any findings. To see which
content was skipped, save the file and run `lintlang scan agent.json --format json`
with the same CLI version and your own filename. Check `not_inspected`.

The extension does not install packages, write source files, or make network
requests. File references are checked against the working tree without invoking Git.
An invalid document reports an inspection error instead of a clean
result. Remote and virtual workspaces are outside this adapter's scope.

## Compatibility checks for maintainers

The bridge uses a single in-memory scan and requires SARIF 2.1.0 from the
same version as the installed distribution. Before importing the scanner
it installs a guard against helper subprocesses. New stable CLI versions
must declare the integer `EDITOR_SCAN_PROTOCOL = 1` in `lintlang.scanner`
while these scanner and report contracts hold. A different protocol or
an unexpected report produces a warning instead of a clean scan.

Run `npm test` here with `LINTLANG_TEST_PYTHON` set to the absolute path
of an isolated CPython with the candidate wheel installed. Repeat for the
recommended 1.0.1 release and the legacy 0.9.0 and 0.9.1 releases.
These tests exercise discovery, unsaved content,
one-based finding locations, input errors, incomplete inspection and
the subprocess guard. The two older releases predate the declaration.
