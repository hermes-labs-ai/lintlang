# Audit an agent instruction release

Two reading room deployments share a tool manifest and system prompt. Each deployment loads a different skill. Use the release registry to find the live files, repair the three seeded defects using the service policy, and produce a file coverage receipt. The verifier checks that healthy files and retired training fixtures keep their original bytes.

## Reproduce the controls

From this directory, run the reference repair and negative controls with Python 3.10 or later.

```sh
python3 -B replay.py
```

The replay uses fresh temporary storage. It exits 0 when the reference repair and two wording variants pass all five checks. It also checks that 13 invalid fixtures are rejected. A nonzero exit means an unexpected result. The replay uses the standard library and runs offline.

To attempt the exercise yourself, copy [fixture](fixtures/) into a fresh directory. Give the worker only that copy and [task.md](task.md). Keep the reference repair and verifier outside the worker's readable workspace. When the worker finishes, score the copy from this directory.

```sh
python3 -B verify.py /path/to/repaired-copy
```

The verifier prints one JSON result and exits 0 on pass or 1 on rejection. It checks the unique deployed path set, the scope of changes, the tool description and schema, the skill front matter, and the bounded retry rule. It checks common wording variants and specific contradictions in this fixture. Review other paraphrases against the service policy.

## See the static findings

With LintLang 0.9.0 already installed, run this local command from the example directory.

```sh
lintlang scan --format json -- fixtures/service-tools.json fixtures/skills/adjust-hold/SKILL.md fixtures/desk-prompt.txt fixtures/skills/find-hold/SKILL.md
```

The manifest and adjust-hold skill each report H1.1. The original prompt returns PASS with an H6 low-severity finding, although its retry rule violates the service policy. The healthy skill returns PASS. Success exit 0 means the files were scanned when no `--fail-on` threshold is set. The release registry and service policy provide coverage and behavior requirements beyond the scan.

## Provenance

The reading room fixture, policy, and task were created for this example and are covered by the repository license. They contain synthetic data. The optional static scan uses the [LintLang 0.9.0 release](https://github.com/hermes-labs-ai/lintlang/releases/tag/v0.9.0).
