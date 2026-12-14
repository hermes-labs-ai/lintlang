# Scan agent instructions in DevPod

Use the same pinned LintLang install across DevPod workspaces. The public
example uses DevPod's Docker provider and the repository's **Try LintLang**
Dev Container. Install [DevPod CLI](https://devpod.sh/docs/getting-started/install)
and start Docker before running the example.

## Try it in a workspace

Add the Docker provider once if it is missing from `devpod provider list`.
Use a fresh workspace ID for the example.

```bash
devpod provider add docker
devpod up github.com/hermes-labs-ai/lintlang --id lintlang-demo --provider docker \
  --ide none --configure-ssh=false \
  --devcontainer-path .devcontainer/lintlang/devcontainer.json
devpod ssh lintlang-demo --agent-forwarding=false --start-services=false
```

In the workspace shell, verify the scanner and try a checked-in sample.

```bash
cd /workspaces/lintlang-demo
lintlang --version
lintlang scan -- samples/clean_config.yaml
```

The example reports `lintlang 0.10.0` and a `PASS` verdict. LintLang scans
the file inside the container without calling a model or contacting a service.
DevPod manages its own workspace and [credential forwarding settings](https://devpod.sh/docs/developing-in-workspaces/credentials).

## Use it in your team's workspace

Copy the `features` entry from the [published Feature example](../published-feature/.devcontainer/devcontainer.json)
into your own `.devcontainer/devcontainer.json`. Keep the exact scanner version
so colleagues see the same findings. The Feature supports Debian and Ubuntu
containers. For a workspace created from a Git URL, update its checkout to the
branch or commit containing the change. Exit the workspace shell and run
`devpod up <workspace-id> --recreate` to rebuild from that checkout.

In your workspace shell, scan the agent instruction you changed, then repeat
the command after editing it. Use a file path relative to the project root.

```bash
lintlang scan -- AGENTS.md
# After addressing findings, use a gate for high or critical findings.
lintlang scan --fail-on fail -- AGENTS.md
```

The advisory command can report findings with exit code 0. With
`--fail-on fail`, a high or critical finding exits 1. Input errors also exit 1.
If `lintlang` is missing, confirm that DevPod loaded the intended configuration
and that the image uses a supported distribution. For an installation failure,
check whether the build can reach the GitHub Release archive and PyPI. The
[Feature setup guide](../../src/lintlang/README.md) describes the runtime and
version requirements.

Exit the workspace shell and run `devpod stop lintlang-demo` to stop the demo.
Run `devpod up lintlang-demo --ide none --configure-ssh=false` to resume it,
or `devpod delete lintlang-demo` to remove the demo workspace and its data.
