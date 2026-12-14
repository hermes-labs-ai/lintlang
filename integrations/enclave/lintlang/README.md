# Check instruction edits inside Eclipse Enclave

This experimental [Enclave feature](https://github.com/eclipse-enclave/enclave/blob/main/docs/extensions/installing.md)
adds the LintLang CLI to the image so you can check a change to `AGENTS.md`
without installing packages during a sandbox session. It runs only when
you invoke it. It adds no host commands, agent hooks or runtime enforcement.

## Install on the host

Use Enclave 1.0.1 with its default base image. Review [install.sh](install.sh)
and the capability summary before confirming. From your project, run

```sh
enclave features add hermes-labs-ai/lintlang --path integrations/enclave/lintlang
enclave features list --features +lintlang
enclave shell --features +lintlang
```

The feature is off by default. Include `--features +lintlang` for sessions
that need it. Changing the selection can rebuild the image.

## Run in the sandbox

```sh
lintlang scan AGENTS.md --fail-on fail
```

For a quick check without editing project files, run these commands separately.

```sh
printf '# Instructions\nRetry until successful.\n' | lintlang scan - --stdin-filename AGENTS.md --fail-on fail
printf '# Instructions\nRetry up to 3 times, then stop.\n' | lintlang scan - --stdin-filename AGENTS.md --fail-on fail
```

The first command reports an unbounded retry (H2) and exits 1. The second
exits 0. A passing static scan cannot establish how an agent will behave.

## Requirements and removal

The build uses the image user's Python 3.10+ and venv to install LintLang
0.10.0 and a compatible PyYAML wheel from PyPI. It needs build-time access
to PyPI and its file host. A missing wheel or a conflicting executable
fails the build. The installation lives in the image, with no added
persistent mounts, credentials or network permissions. Scans work offline.

On the host, use `enclave features update lintlang` to review updates or
`enclave features remove lintlang` to uninstall. Remove any explicit
`+lintlang` selection too. Existing sessions keep their image.
