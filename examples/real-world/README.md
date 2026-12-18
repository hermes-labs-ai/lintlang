# Real-world examples

The transcript examples have `commands.txt` (the exact `lintlang` invocations), `expected-output.txt` (combined output and exit code, see each example for the recorded version) and a `README.md` for each input. `tests/test_real_world_examples.py` re-runs every `commands.txt` and compares the result to `expected-output.txt`. The merged-fix replay fetches public Git snapshots on demand.

| Example | Input | Shows |
| --- | --- | --- |
| [Plain-text prompt in CI](plain-text-ci/) | Synthetic README.txt and AGENTS.md | See which file automatic discovery leaves out of a passing scan |
| [Retry bounds](retry-bounds/) | 12 synthetic cases and an optional replay of 782 published files | Distinguish a retry instruction from a warning about loops |
| [Merged fixes](merged-fixes/) | Exact before-and-after commits from two merged upstream PRs | A broken instruction reference and a skill directory mismatch go from `REVIEW` to `PASS` |
| [openrouter-skill-benchmarks](openrouter-skill-benchmarks/) | A published `SKILL.md`, pinned by commit | A clean PASS with one LOW finding on a real skill file |
| [okta-tool-manifest](okta-tool-manifest/) | A 16-tool excerpt of a real MCP manifest | A HIGH H1.2 and two MEDIUM H1.6 findings with file and line locations |
| [skill-empty-description](skill-empty-description/) | A `SKILL.md` with an empty `description:` | HIGH H1.1, the exit code, and the one-line fix |
| [skill-description-length](skill-description-length/) | A `SKILL.md` with a description over 1,024 characters and a pinned upstream case | HIGH H1.7 and a metadata gate for plugin releases |
| [ci-gate-exit-codes](ci-gate-exit-codes/) | The Okta manifest, an empty description, and an unreadable manifest | What `--fail-on` does to the exit code, and why an input error is never a pass |
| [baseline-tool-manifest](baseline-tool-manifest/) | A 15-tool MCP manifest | Adopting a gate on existing findings with `--write-baseline` and `--baseline` |

Third-party inputs are listed with their commit, path, license and sha256 in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

Refresh the transcripts after an intentional output change with `python tests/test_real_world_examples.py --regenerate`, then read the diff.

A clean scan in any of these examples reports what selected checks found in recognized content. It is not evidence that a tool or skill is correct or safe.
