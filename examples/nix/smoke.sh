#!/usr/bin/env bash
set -euo pipefail

flake=$1
test "$(nix run --no-write-lock-file "$flake" -- --version)" = 'lintlang 0.10.0'

fixture_dir=$(mktemp -d)
trap 'rm -r -- "$fixture_dir"' EXIT
cd "$fixture_dir"
printf '# Instructions\n\nYou are a ticket summary agent. Keep trying until you succeed.\n' > AGENTS.md

nix run --offline "$flake" -- scan --format json -- AGENTS.md > advisory.json
jq -e 'length == 1 and .[0].verdict == "FAIL" and [.[0].structural_findings[].code] == ["H2"]' advisory.json

if nix run --offline "$flake" -- scan --format json --fail-on fail -- AGENTS.md > gated.json; then
  echo 'Expected the gate to block the finding.' >&2
  exit 1
else
  test "$?" -eq 1
fi
cmp advisory.json gated.json

printf '# Instructions\n\nYou are a ticket summary agent. If the lookup fails, stop and report the error.\n' > AGENTS.md
nix shell --offline "$flake" --command lintlang scan --format json --fail-on fail -- AGENTS.md > corrected.json
jq -e 'length == 1 and .[0].verdict == "PASS" and .[0].structural_findings == []' corrected.json
