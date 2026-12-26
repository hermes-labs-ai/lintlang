#!/bin/bash
set -euo pipefail

LINTLANG_EXPECTED_OS="ubuntu 26.04" exec "$(dirname "$0")/test.sh"
