#!/bin/bash
set -euo pipefail

source dev-container-features-test-lib

# The image's own Python must stay separate from, and untouched by, the Feature.
check "image python3 is not the distribution interpreter" bash -c '[ "$(command -v python3)" != /usr/bin/python3 ]'
check "image python3 cannot import LintLang" bash -c '! python3 -c "import lintlang" 2>/dev/null'
check "image pip does not list LintLang" bash -c '! python3 -m pip show lintlang >/dev/null 2>&1'

LINTLANG_EXPECTED_OS="debian 12" exec "$(dirname "$0")/test.sh"
