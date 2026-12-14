# LintLang for GitHub Copilot CLI

Register the Hermes Labs marketplace and install its LintLang plugin:

```bash
copilot plugin marketplace add hermes-labs-ai/lintlang
copilot plugin install lintlang@lintlang
```

If the `lintlang` marketplace is already registered, run
`copilot plugin marketplace update lintlang` to refresh it. If the older
catalog installed the Claude Code skill in Copilot, run
`copilot plugin uninstall lintlang`, then install `lintlang@lintlang` as above.

In a new Copilot CLI session, use `/skills list` to confirm that
`lintlang-audit` loaded. Ask Copilot to audit a named file, for example:

```text
Use lintlang-audit to scan .github/copilot-instructions.md and report its verdict and findings.
```

The skill scans the named agent instruction, tool definition, or prompt file
with LintLang and summarizes its static findings. It does not scan all files
automatically or change the target. Install the scanner separately with
`python -m pip install lintlang==0.10.0`, or have `uvx` available to run that
release on demand. The plugin itself does not include the Python package.
Python 3.10+ is required for the scanner. A scan makes no LLM or network calls;
installing the scanner may download packages. A `PASS` verdict only means that
the selected static checks found no covered issue above `LOW`.

To remove the plugin, run `copilot plugin uninstall lintlang`.

This plugin uses the [Agent Plugins 1.0 format](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/plugins-creating).
The marketplace commands are documented in the
[Copilot CLI plugin reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-plugin-reference#copilot-plugin-marketplace-alias-marketplaces-subcommands).
