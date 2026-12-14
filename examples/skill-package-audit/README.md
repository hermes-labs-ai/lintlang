# Check the skill package you are about to share

Run this check after your skill packager and before uploading or attaching the
archive to a release. It compares the packaged `SKILL.md` with the reviewed
file and sends the matching bytes to LintLang. A stale package stops the check
even when the current source would pass. The script reads one archive member
without extracting the archive or running its contents.

## First run

From the LintLang checkout, use Python 3.10 or later to create a disposable
environment and a small skill package. This builds a ZIP with the folder layout in the
[Claude custom skill guide](https://support.claude.com/en/articles/12512198-how-to-create-custom-skills).

```bash
demo_dir="$(mktemp -d)"
python3 -m venv "$demo_dir/venv"
python="$demo_dir/venv/bin/python"
"$python" -m pip install "lintlang==0.10.0"
checker=examples/skill-package-audit/check.py
skill_dir="$demo_dir/retry-count"
package="$demo_dir/retry-count.zip"
mkdir "$skill_dir"
cat > "$skill_dir/SKILL.md" <<'EOF'
---
name: retry-count
description: Count words in a text file when the user asks for a word count.
---

# Word count

Retry until success.
Return the word count as an integer.
EOF
(cd "$demo_dir" && "$python" -m zipfile -c "$package" retry-count)
"$python" "$checker" "$skill_dir" "$package"
```

The scan reports `H2` on the unbounded retry. Advisory mode preserves exit 0
for findings. Add `--fail-on review` to the command to exit 1 on a REVIEW or
FAIL verdict.

## Repeat after editing

```bash
"$python" - "$skill_dir/SKILL.md" <<'PY'
from pathlib import Path
import sys

source = Path(sys.argv[1])
source.write_text(
    source.read_text(encoding="utf-8").replace(
        "Retry until success.",
        "Retry at most three times. Stop after three failed attempts and return the error.",
    ),
    encoding="utf-8",
)
PY
"$python" "$checker" "$skill_dir" "$package"  # Exit 2. The package is stale.
(cd "$demo_dir" && "$python" -m zipfile -c "$package" retry-count)
"$python" "$checker" "$skill_dir" "$package" --fail-on review  # PASS, exit 0.
```

For your own skill, supply the folder you reviewed and the final archive your
packager produced. Use one top-level folder with the reviewed folder's name
and an exact `SKILL.md` member. Package member names use forward slashes and
canonical paths, and symbolic links fail the check. The
[Anthropic skill-creator packager](https://github.com/anthropics/skills/blob/c82f95bc9d46711013adb11f692bcd915f559ce0/skills/skill-creator/scripts/package_skill.py)
produces a ZIP-format `.skill` file that the same check accepts. If the checker
exits 2, rebuild from the reviewed folder and confirm you passed the new archive.

Keep the [source validation](../../docs/integrations.md#skill-authoring) and
[behavioral evals](https://agentskills.io/skill-creation/evaluating-skills) in your
authoring workflow. The archive scan covers the one `SKILL.md` member and its
structural findings. Resource files, uploader acceptance, trigger behavior,
and runtime behavior require their own checks.
