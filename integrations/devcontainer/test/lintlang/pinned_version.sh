#!/bin/bash
set -euo pipefail

LINTLANG_EXPECTED_VERSION=0.8.3 LINTLANG_EXPECTED_OS="debian 12" exec "$(dirname "$0")/test.sh"
