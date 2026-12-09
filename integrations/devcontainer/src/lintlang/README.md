# LintLang Dev Container Feature

Installs an exact LintLang release in an isolated virtual environment and exposes
the `lintlang` command at `/usr/local/bin/lintlang`.

```json
{
  "features": {
    "ghcr.io/hermes-labs-ai/lintlang/lintlang:1": {}
  }
}
```

The default package pin is LintLang `0.9.0`. Override it only with an exact
released PyPI version:

```json
{
  "features": {
    "ghcr.io/hermes-labs-ai/lintlang/lintlang:1": {
      "version": "0.9.0"
    }
  }
}
```

Feature 1.1.0 changed the default from LintLang `0.7.0` to `0.9.0`. A newer
scanner can report findings that an older one did not, so set `"version"`
explicitly when a container must keep an earlier scanner.

This Feature currently supports Debian/Ubuntu base images on `amd64` and
`arm64`. It uses the distribution interpreter at `/usr/bin/python3` (3.10 or
newer) and installs `python3`, `python3-venv`, or `ca-certificates` through
`apt-get` only when they are missing. LintLang and its dependencies are
installed from wheels into `/opt/lintlang-<version>`, so a Python or `pip`
provided by the image or user is neither used nor modified. Alpine, RPM-based
images, unsupported architectures, non-exact versions, and non-root Feature
installation are rejected explicitly.

After installation:

```bash
lintlang scan AGENTS.md --fail-on fail
```

LintLang is zero-LLM and deterministic. A `FAIL` scan is an expected analyzer
result, while a missing or malformed input remains an error.

## Publishing

The repository workflow validates this Feature on pull requests and publishes
only from `main` through the protected `devcontainer-publish` environment. The
environment must provide a dedicated `DEVCONTAINER_GHCR_TOKEN` secret with
permission to publish the repository's GHCR package; the workflow's default
job token remains read-only and repository tag creation is disabled.
