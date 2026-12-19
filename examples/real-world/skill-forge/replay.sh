#!/usr/bin/env bash
set -euo pipefail

repo=https://github.com/armelhbobdad/bmad-module-skill-forge.git
base=8ecfbad2b18dcece49c66f7bf53f87fa1e4e991b
head=4dc5ddff1c969c7145d26427d9ec165fb1a85398
export UV_PYTHON=3.12

# Point TMPDIR at the desired scratch volume before running.
scratch_parent="$(cd -- "${TMPDIR:-/tmp}" && pwd -P)"
export TMPDIR="$scratch_parent"
scratch="$(mktemp -d "$scratch_parent/skill-forge-lintlang.XXXXXXXX")"
trap 'rm -rf -- "$scratch"' EXIT
git init --bare -q "$scratch/source"
git -C "$scratch/source" fetch --depth=1 "$repo" "$base" "$head"

for revision in base head; do
  mkdir "$scratch/$revision"
  git -C "$scratch/source" archive "${!revision}" | tar -x -C "$scratch/$revision"
  (
    cd "$scratch/$revision"
    echo "Skill Forge $revision ${!revision}"
    npm run lint:instructions
    uvx --isolated lintlang@0.10.0 scan skills --fail-on fail --format json > "$scratch/$revision.json"
  )
  jq -e '
    (group_by(.verdict) | map({key: .[0].verdict, value: length}) | from_entries)
      == {PASS: 271, REVIEW: 10, SKIPPED: 149}
  ' "$scratch/$revision.json" > /dev/null
  jq -r '.[] | select(.verdict == "REVIEW") | .file as $file |
    .structural_findings[] | select(.severity == "medium") |
    [$file, .code, .evidence] | @tsv' "$scratch/$revision.json" |
    LC_ALL=C sort > "$scratch/$revision-reviews.tsv"
done

# Compare review identities after the wording edits, allowing source lines to move.
diff -u "$scratch/base-reviews.tsv" "$scratch/head-reviews.tsv"
printf '\nUnchanged medium findings (file, rule, evidence)\n'
cat "$scratch/head-reviews.tsv"
