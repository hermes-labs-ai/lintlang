# shellcheck shell=bash
# Starts lintlang_after_tool.py for Gemini CLI on macOS and Linux. hooks.json runs this file
# with bash. PowerShell, which Gemini CLI uses on Windows, continues at the line after it.
#
# Gemini CLI replaces the result of a finished edit with the hook's error unless the hook
# exits 0 or 1. A missing uv exits 127 and a uv that cannot start Python exits 2, so report
# either one as a skipped check and exit 0.

skip() {
  local text="LintLang did not check this file because $1. The edit itself is not affected."
  printf '{"systemMessage": "%s", "hookSpecificOutput": {"hookEventName": "AfterTool", "additionalContext": "%s"}}\n' \
    "$text" "$text"
  exit 0
}

command -v uv >/dev/null 2>&1 || skip "uv was not found on PATH"

# At the timeout Gemini CLI signals only this shell, then waits for uv to close its output.
# uv is the only background job. Use $! even if cancelled before the next command.
trap '[ -z "$!" ] || kill "$!"; exit 1' TERM INT HUP

exec 3<&0 # bash gives a background command an empty stdin, so pass the event explicitly
uv run --quiet --no-project --with PyYAML==6.0.3 -- python "${BASH_SOURCE[0]%.sh}.py" <&3 &
wait "$!"
status=$?
[ "$status" -eq 0 ] || skip "uv could not run the scanner (exit $status)"
