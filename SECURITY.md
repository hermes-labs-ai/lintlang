# Security Policy

## Report a vulnerability privately

Email [roli@hermes-labs.ai](mailto:roli@hermes-labs.ai). Include the LintLang
version, installation source, affected integration and a minimal description
of the impact. Share only sanitized example inputs and diagnostics. Keep
credentials, private prompts and other sensitive content out of reports and
public issues.

Maintainers assess reports and coordinate disclosure with reporters.

## Supported versions

Security fixes are made for the latest stable [LintLang release](https://github.com/hermes-labs-ai/lintlang/releases/latest).
Updates to integrations and marketplaces follow their respective release paths.
Check which CLI version your integration actually runs.

## Trust boundaries

- CLI scans and preflight run locally without model calls. Installation and
  integration hosts may separately use the network to retrieve packages or
  upload reports.
- LintLang reads the named input or eligible files in the selected directories.
  Explicitly requested fixes and output options write files. Repository scans do
  not follow discovered symlinks. Treat the selected workspace, working
  directory and installed tooling as part of the scan's trust boundary.
- Reports can contain paths and excerpts from inputs. Share JSON, SARIF and
  terminal output only with readers allowed to see those inputs.
- Run scans of untrusted repositories with least-privilege credentials,
  appropriate process limits and read-only inputs where possible. A clean
  result covers the selected static checks and recognized inputs.
