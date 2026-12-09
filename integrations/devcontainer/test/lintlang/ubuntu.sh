#!/bin/bash
set -euo pipefail

LINTLANG_EXPECTED_OS="ubuntu 24.04" exec "$(dirname "$0")/test.sh"
