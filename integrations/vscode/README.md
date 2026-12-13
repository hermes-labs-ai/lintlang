# LintLang for VS Code

Use **LintLang: Scan Active Instruction File** to audit the current local
document in a trusted workspace folder. Findings appear in Problems and in the
editor. The command scans the current buffer, including unsaved edits to a
named file, and clears its previous diagnostics when the buffer changes.
LintLang's released file-discovery rules distinguish supported agent
instruction files from ordinary Markdown. An unassociated untitled buffer
needs a supported filename before it can be scanned.

## Setup

Install [LintLang for VS Code](https://marketplace.visualstudio.com/items?itemName=hermes-labs-ai.lintlang)
in VS Code 1.96 or later. The extension and CLI have independent versions.
This source tree supports LintLang 0.9.0, 0.9.1 and stable releases
that declare editor protocol 1. For a new installation, use
[LintLang 0.9.1](https://pypi.org/project/lintlang/0.9.1/).

In a new folder you control, create a dedicated environment with CPython
3.10 or later. Keep this folder while the extension uses its Python.

**macOS or Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install lintlang==0.9.1
.venv/bin/python -c "import sys; print(sys.executable)"
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install lintlang==0.9.1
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
of an isolated CPython with the candidate wheel installed. Repeat for
0.9.0 and 0.9.1. These tests exercise discovery, unsaved content,
one-based finding locations, input errors, incomplete inspection and
the subprocess guard. The two older releases predate the declaration.
