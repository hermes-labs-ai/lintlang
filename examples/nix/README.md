# Run the LintLang scanner with Nix

If you installed a LintLang skill or plugin through [agents.nix](https://sudosubin.github.io/agents.nix/),
add the scanner to the environment where your agent runs. The skill checks for
`lintlang` on `PATH` before trying its package-runner fallback.

## Run your first scan

Use Nix with `nix-command` and `flakes` enabled on x86-64 or ARM64 Linux, or
Apple Silicon macOS. Run these commands from the root of a project with an
`AGENTS.md`, or substitute your instruction path.

```bash
lintlang_flake='github:hermes-labs-ai/lintlang?dir=examples/nix#lintlang'
nix run "$lintlang_flake" -- --version
nix run "$lintlang_flake" -- scan -- AGENTS.md
```

This example installs the LintLang 0.10.0 PyPI wheel by hash. The lock file
pins Nixpkgs, including Python and PyYAML. The initial build may need access to
GitHub, PyPI, and the Nix binary cache. A scan itself runs without model or
network calls.

## Use it for subsequent edits

Enter a shell with the scanner on `PATH`, then launch your agent from that
shell. An agent already running outside the shell needs to be restarted
there to inherit its `PATH`.

```bash
nix shell "$lintlang_flake"
lintlang scan -- AGENTS.md
# After fixing findings, run the scan again with an optional gate.
lintlang scan --fail-on fail -- AGENTS.md
```

An advisory scan can report findings and exit 0. The gate exits 1 on high
or critical findings. Missing or unreadable input also exits 1. To use
the same package across a team, lock the [flake input](https://nix.dev/concepts/flakes)
or use a full LintLang commit in the reference. See `nix flake metadata`
with `"${lintlang_flake%#*}"` for the locally resolved revision.

For offline reuse, put the checkout and package in the Nix store first.
From a LintLang clone, build `./examples/nix#lintlang` once and then use
`nix run --offline ./examples/nix#lintlang -- scan -- /path/to/AGENTS.md`.
Offline mode requires the flake inputs and built scanner to remain in your
local store. For a team shell, add the flake as an input with
`inputs.lintlang.url = "github:hermes-labs-ai/lintlang?dir=examples/nix"`
and add `inputs.lintlang.packages.${system}.lintlang` to the shell packages.

The [smoke workflow](../../.github/workflows/nix-example.yml) exercises the
build and scanner on all three platforms.
