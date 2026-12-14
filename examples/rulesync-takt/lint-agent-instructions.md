---
targets: [takt]
description: Check the repository's root agent instructions before completing the edit step.
takt:
  machine_check: true
  command: lintlang scan AGENTS.md --format json --fail-on fail
  cwd: .
  timeout_ms: 10000
  enforcement: required
  max_attempts: 1
  on_exhausted: abort
  steps: [edit]
---
