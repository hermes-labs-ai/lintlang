# Which copy of SKILL.md passed?

A reviewer scans a skill called `ship-check`. A packager moves it to
`release-step/` without changing a byte. Can the reviewer carry the pass
over to the new location?

| Path given to LintLang 0.10.0 | Verdict | Skill descriptions inspected |
| --- | --- | ---: |
| `ship-check/SKILL.md` | PASS | 1 |
| `release-step/SKILL.md` | REVIEW · H1.9 | 1 |
| `note.md` | PASS | 0 |

**Rescan the packaged path.** The second folder differs from the skill’s
declared name. An ordinary Markdown scan checks the instructions but omits
the skill description count. Its PASS cannot answer the packaging question.
Check the target host’s naming rules before changing either name.

## Reproduce the three scans

From this directory, use a POSIX shell and [uv](https://docs.astral.sh/uv/).
The first run may download LintLang. This part needs no Node.js or Knolo.

```sh
work=$(mktemp -d) && (
  set -e
  mkdir "$work/ship-check" "$work/release-step"
  for file in ship-check/SKILL.md release-step/SKILL.md note.md; do
    cp fixture.md "$work/$file"
  done
  cd "$work"
  uvx --isolated lintlang@0.10.0 scan ship-check/SKILL.md release-step/SKILL.md note.md --format json
)
```

Match `file` and `verdict` to [the saved observations](evidence/scans.json).
The example saves `structural_findings[].code` as `codes` and
`inspected.skill_description` as `skillDescription`, using zero when the
count is absent. All three files have the same
SHA-256. For your own ZIP, use the [package check](../skill-package-audit/README.md)
to compare a reviewed skill with its archived copy.

## Check another reviewer’s evidence

Suppose your teammate sends the [ordinary receipt](evidence/ordinary.receipt.json)
as evidence that `release-step/SKILL.md` passed. The receipt verifies.
It records a search for the wrong case.

The optional [Knolo](https://github.com/HiveForensics-AI/knolo-core) example
includes three short records in one local [V5 image](evidence/skills.v5).
Use Node.js 24, npm and uv. Run these commands from this directory.

```sh
npm ci --ignore-scripts --no-audit --no-fund
uv run --no-project --python 3.12 --with lintlang==0.10.0 node replay.mjs
```

The [replay](replay.mjs) runs fresh scans and checks the image against
[its SHA-256 and state root](evidence/pin.json). It starts the locked Knolo
MCP server over stdio and searches for `aligned`, `mismatch` and `ordinary`.
For each search it compares the returned text to the fresh observation
and the returned object and byte range to the saved receipt. It also
checks the outputs of `receipt verify` and `receipt cite`. After installing
dependencies, the replay uses local files and requires no model or account.

A successful run prints three verified records and rejects four invalid
uses of a result. Try substituting a pass from another folder, treating
the Markdown scan as a skill check, accepting a REVIEW as a PASS, or
changing the reviewed bytes. Each breaks a different condition.

To verify just one receipt from the same directory after installation:

```sh
node_modules/.bin/knolo receipt verify evidence/mismatch.receipt.json --pack evidence/skills.v5
node_modules/.bin/knolo receipt cite evidence/mismatch.receipt.json --pack evidence/skills.v5
```

Compare [both outputs](evidence/mismatch.checks.json) with the returned
values. A receipt checks the recorded retrieval against a pinned image.
Only a fresh scan tests whether the observation still holds. Neither
establishes runtime behavior.

To build another copy, append `build` to the replay command. It needs
a fresh `new-evidence/` output path. The builder uses an empty temporary
home, generates only the three synthetic notes, exports the skills image
and runs `receipt export --redact` for each search. Receipts retain search
terms and may differ between runs. No private skills or transcripts are
needed. The fixture, records and example use the repository’s
[Apache-2.0 license](../../LICENSE).
