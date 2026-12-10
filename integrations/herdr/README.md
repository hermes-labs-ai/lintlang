# LintLang for Herdr

Review the current Git checkout's root `AGENTS.md` in a Herdr popup. Findings
point to instruction changes you can review before an agent reads the file.

## Install

Requires Herdr 0.9.5 or later on macOS or Linux, Git, and Python 3.10 or later.
Install LintLang 0.9.0 on the Herdr server's `PATH` first. The example uses
[`uv`](https://docs.astral.sh/uv/).

```sh
uv tool install 'lintlang==0.9.0'
herdr plugin install hermes-labs-ai/lintlang/integrations/herdr
```

## Run an audit

In the Herdr pane for the checkout or worktree you want to inspect, run:

```sh
herdr plugin pane open --plugin hermes-labs.lintlang --entrypoint audit
```

The popup shows LintLang's advisory verdict and any findings. Press Enter to
close it, then rerun the command after editing your instructions. If the pane
has moved into a subdirectory, the audit still uses the closest Git checkout
root. A missing, nonregular, or symbolic-link `AGENTS.md` stops the audit.

The popup checks the document itself. To include repository-relative reference
checks, run `lintlang scan AGENTS.md` from the checkout root.

The single-file scan uses the already installed scanner. Setup downloads the
scanner and its dependencies. The plugin has no build steps, automatic hooks,
network or model calls during the scan, or file rewrites. A clean report covers
only the static checks exercised by the selected file.

```sh
herdr plugin uninstall hermes-labs.lintlang
```
