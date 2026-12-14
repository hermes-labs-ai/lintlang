# Replay two merged fixes

Run the released [LintLang 0.9.0](https://pypi.org/project/lintlang/0.9.0/) gate on the exact commits before and after two maintainer-merged fixes. You need [uv](https://docs.astral.sh/uv/getting-started/installation/), Git with partial and sparse checkout support, and access to PyPI and GitHub.

## Run without a checkout

From a new empty directory, use `curl` to download the [commit-pinned replay](https://github.com/hermes-labs-ai/lintlang/blob/b63df6e6db8c6a85463de2ee984d4e53e5ec39da/examples/real-world/merged-fixes/replay.py) and run it with uv. Both the script and the snapshots are public.

```bash
curl --fail --silent --show-error --location \
  https://raw.githubusercontent.com/hermes-labs-ai/lintlang/b63df6e6db8c6a85463de2ee984d4e53e5ec39da/examples/real-world/merged-fixes/replay.py \
  --output lintlang-merged-fixes.py &&
uv run --no-project --isolated --with lintlang==0.9.0 python -I lintlang-merged-fixes.py
```

From the root of an existing LintLang checkout, you can run the same replay without downloading the script.

```bash
uv run --no-project --isolated --with lintlang==0.9.0 python -I examples/real-world/merged-fixes/replay.py
```

## Read the two results

The script fetches the pinned commits into temporary partial Git repositories, checks out only the named Markdown files, and runs `lintlang scan --fail-on review --format json` on each. The DBHub scan uses the tracked paths in the Git index to resolve references even when those paths are outside the sparse checkout. The replay prints one JSON result and exits zero when both pairs reproduce the expected findings and exit codes.

| Merged fix | Input before and after | Expected result |
| --- | --- | --- |
| [DBHub #447](https://github.com/bytebase/dbhub/pull/447) | `CLAUDE.md` | Medium `H4.5` on `reference:src/interfaces/connector.ts`, `REVIEW` (exit 1) → `PASS` (exit 0) |
| [DeerFlow #5656](https://github.com/bytedance/deer-flow/pull/5656) | `skills/public/vercel-deploy-claimable/SKILL.md` → `skills/public/vercel-deploy/SKILL.md` | Medium `H1.9` on `frontmatter.name`, `REVIEW` (exit 1) → `PASS` (exit 0) |

## Provenance

| Source | Before | Merged result |
| --- | --- | --- |
| DBHub | [`8c09c868894f1ea011565ec35215ac36e5638c1f`](https://github.com/bytebase/dbhub/commit/8c09c868894f1ea011565ec35215ac36e5638c1f) | [`c02dfc809c8fcedfd058227c114219f2a4f38937`](https://github.com/bytebase/dbhub/commit/c02dfc809c8fcedfd058227c114219f2a4f38937) |
| DeerFlow | [`36b124c7fc61d618ff099fc230920291dc1b0abb`](https://github.com/bytedance/deer-flow/commit/36b124c7fc61d618ff099fc230920291dc1b0abb) | [`61ae228b0e9485840c38ec48274d36c77f6b7d6e`](https://github.com/bytedance/deer-flow/commit/61ae228b0e9485840c38ec48274d36c77f6b7d6e) |

This is a historical replay of static findings on two files before and after accepted changes.

To check later edits in your own repository, [set up an advisory pull request check](../../../docs/github.md#try-one-advisory-check) for the tracked file your agent reads.
