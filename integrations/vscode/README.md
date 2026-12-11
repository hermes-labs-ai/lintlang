# LintLang for VS Code

Use **LintLang: Scan Active Instruction File** to audit the current local
document in a trusted workspace folder. Findings appear in Problems and in the
editor. The command scans the current buffer, including unsaved edits to a
named file, and clears its previous diagnostics when the buffer changes.
LintLang's released file-discovery rules distinguish supported agent
instruction files from ordinary Markdown. An unassociated untitled buffer
needs a supported filename before it can be scanned.

## Setup

1. Install [LintLang 0.9.0](https://pypi.org/project/lintlang/0.9.0/) into a
   dedicated CPython 3.10+ environment, for example by running
   `python -m pip install lintlang==0.9.0` inside an active virtual environment.
2. Set `lintlang.pythonPath` in **User Settings** to the absolute path of that
   environment's Python executable. The extension uses this user setting even
   when a workspace defines its own settings.
3. Open a supported file in a trusted local workspace and run the command from
   the Command Palette.

The extension starts the installed CLI only when you run the command. It sends
the buffer over standard input and displays the CLI's SARIF findings. The
extension does not install packages, write source files, or make network
requests. File references are checked against the working tree without invoking Git.
An invalid document reports an inspection error instead of a clean
result. Remote and virtual workspaces are outside this adapter's scope.
