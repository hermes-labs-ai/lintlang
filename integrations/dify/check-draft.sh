#!/usr/bin/env bash
set -euo pipefail

usage() {
    printf '%s\n' \
        'Capture a baseline from a published Dify revision and review its findings:' \
        '  bash check-draft.sh capture APP_ID PUBLISHED_VERSION_ID BASELINE.json' \
        'Gate a current draft against the reviewed baseline:' \
        '  bash check-draft.sh check APP_ID BASELINE.json' >&2
    exit 2
}

uuid_pattern='^[[:xdigit:]]{8}(-[[:xdigit:]]{4}){3}-[[:xdigit:]]{12}$'
mode=${1:-}
app_id=${2:-}
[[ $app_id =~ $uuid_pattern ]] || usage

export_args=(export console_app dsl --app-id "$app_id")
case "$mode" in
    capture)
        [[ $# == 4 && $3 =~ $uuid_pattern ]] || usage
        export_args+=(--workflow-id "$3")
        scan_args=(--write-baseline "$4")
        ;;
    check)
        [[ $# == 3 ]] || usage
        scan_args=(--baseline "$3" --fail-on fail)
        ;;
    *) usage ;;
esac

# Require a successful export before starting the isolated scanner environment.
response=$(difyctl "${export_args[@]}")
source_pin='git+https://github.com/hermes-labs-ai/lintlang.git@13748473c5ad6bdb93daf9f432149d61740d2201'
validate_and_scan=$(cat <<'PYTHON'
import io
import json
import sys

import yaml

from lintlang.cli import main
from lintlang.parsers import parse_yaml


def reject(message):
    print(message, file=sys.stderr)
    sys.exit(2)


try:
    response = json.load(sys.stdin.buffer)
except (UnicodeError, json.JSONDecodeError):
    reject("Dify CLI returned malformed JSON.")

text = response.get("data") if isinstance(response, dict) else None
if not isinstance(text, str) or not text.strip():
    reject("Dify export must contain one nonempty DSL string.")

filename, *flags = sys.argv[1:]
try:
    original = text.encode("utf-8")
    config = parse_yaml(text, source_file=filename)
except (ValueError, RecursionError, yaml.YAMLError):
    reject("Dify export contains invalid YAML.")

if config.kind != "dify":
    reject("Dify export must be a Workflow or Chatflow DSL document.")
if not config.prompt_paths:
    reject("Dify export has no authored LLM system or completion prompts.")

# The CLI applies the baseline and gate to exactly the validated DSL bytes.
with io.TextIOWrapper(io.BytesIO(original), encoding="utf-8") as validated:
    sys.stdin = validated
    sys.exit(main(["scan", "--stdin-filename", filename, *flags, "--", "-"]))
PYTHON
)
printf '%s\n' "$response" \
    | uvx --isolated --from "$source_pin" python -I -c "$validate_and_scan" \
        "dify-$app_id.yml" "${scan_args[@]}"
