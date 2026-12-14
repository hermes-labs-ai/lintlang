#!/bin/sh
set -eu
cd "$(dirname "$0")"

export PROMPTFOO_DISABLE_TELEMETRY=1
export PROMPTFOO_DISABLE_UPDATE=1

lintlang scan --fail-on review prompts/support-triage.json
promptfoo validate config -c promptfooconfig.yaml
promptfoo eval -c promptfooconfig.yaml --no-cache --no-table --no-share --no-write
