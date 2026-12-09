#!/bin/bash
set -euo pipefail

# The scenario runner invokes a script named after the scenario key.
LINTLANG_EXPECTED_OS="debian 12" exec "$(dirname "$0")/test.sh"
