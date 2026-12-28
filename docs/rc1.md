# Try LintLang 1.0.0rc1

Can your workflow still read the report and make the right decision?
Try a conflict that 0.10.0 misses, then compare your own inputs.
**0.10.0 remains the stable release.** Keep blocking jobs pinned while you test.
[Report a problem](https://github.com/hermes-labs-ai/lintlang/issues/new?template=bug_report.yml)
or [share a test result](https://github.com/hermes-labs-ai/lintlang/issues/new?template=release_feedback.yml).

Use the CLI in isolation. Leave editor and automation environments on
0.10.0. The [Herdr](../integrations/herdr/README.md) and
[OpenCode](../integrations/opencode/README.md) adapters reject prereleases.
The published [VS Code extension](../integrations/vscode/README.md) also
expects a stable scanner. Keep its Python path unchanged.

## Run a two-file check

First check that [PyPI lists both RC1 downloads](https://pypi.org/project/lintlang/1.0.0rc1/#files).
The GitHub release appears first. If the wheel or source archive is missing,
wait for publication to finish before running either example.

Start in a **new empty folder** outside your project. These commands create
two files and a virtual environment. You need Python 3.10 or later with
`venv` and pip. Installation downloads packages. The scan runs locally
without an API key, model or repository checkout.

### macOS or Linux

```sh
python3 -m venv .rc
.rc/bin/python -m pip install 'lintlang==1.0.0rc1'
.rc/bin/lintlang --version
printf '%s\n' '# Instructions' 'Always run tests' 'before shipping.' > AGENTS.md
printf '%s\n' '# Instructions' 'Never run tests before shipping.' > CLAUDE.md
.rc/bin/lintlang scan AGENTS.md CLAUDE.md --orchestration --fail-on review
echo "$?"
```

### Windows PowerShell

This example uses Python 3.12. Native verification is pending in
[#488](https://github.com/hermes-labs-ai/lintlang/issues/488).

```powershell
py -3.12 -m venv .rc
.\.rc\Scripts\python.exe -m pip install 'lintlang==1.0.0rc1'
.\.rc\Scripts\lintlang.exe --version
Set-Content -Encoding utf8 AGENTS.md -Value '# Instructions','Always run tests','before shipping.'
Set-Content -Encoding utf8 CLAUDE.md -Value '# Instructions','Never run tests before shipping.'
.\.rc\Scripts\lintlang.exe scan AGENTS.md CLAUDE.md --orchestration --fail-on review
$LASTEXITCODE
```

### What to expect

Check that the version says `lintlang 1.0.0rc1`. The scan should **exit 1**
on purpose. RC1 joins the wrapped sentence in `AGENTS.md` and finds the
opposite instruction in `CLAUDE.md`. It reports one medium `O1` at
`AGENTS.md:2 vs CLAUDE.md:2`. The finding appears on the first file only.

| Same check with `--orchestration --fail-on review` | AGENTS.md | CLAUDE.md | Exit |
| --- | --- | --- | --- |
| 0.10.0 with the original files | PASS | PASS | 0 |
| RC1 with the original files | REVIEW | PASS | 1 |
| RC1 after changing “Never” to “Always” in CLAUDE.md | PASS | PASS | 0 |

Try adding `--format json` to the scan before editing. Look for two rows
and check `structural_findings` on the first. Keep stderr separate. Then
make the one-word edit and rerun the scan. Use synthetic files for this
exercise. Real instructions may need different rules in different contexts.

## Migrate from 0.10.0

1. **Keep a control.** Run your existing command with 0.10.0, then use the
   full path to the RC executable in a separate, non-blocking job. Use the
   same commit, working directory, exclusions, baseline, flags and Python
   version. Capture both exit statuses. Skip write operations such as
   `--fix` and `--write-baseline` during comparison.
2. **Check what changed.** Compare inspected paths, errors, skips, rule
   codes, severities and locations before comparing totals. Discovery now
   includes `AGENTS.override.md`, Markdown in `.claude/rules/` and Copilot
   agent profiles in `.github/agents/`. Check skill headers for duplicate
   YAML keys or missing closing delimiters. Review retry limits where H2
   appears. If you already use `--orchestration`, soft wraps can now
   surface O1.
3. **Exercise your integration.** Check the [1.x contracts](compatibility.md#stability-in-1x).
   Keep existing [baseline-v1 files](baselines.md) and review any reopened
   findings individually. GitLab O1 fingerprints may change on upgrade as
   they now track the peer path independently of line numbers. SARIF
   includes related locations for conflicts. Check which runner your
   editor, Action or hook selects. Installing the Python package separately
   leaves those pins in place.
4. **Try one new check at a time.** For example, append
   `--require-directive 'Keep logs private.'` to the corrected pair.
   Expect one medium `O4` and exit 1 because neither document contains that
   rule. For separate workspaces, see [independent roots](github.md#check-independent-workspaces).
   Reserve new flags for the RC job.

**Roll back** by using your original executable and job configuration.
The example never activates the RC environment. You can discard the
disposable folder when done. To reproduce the stable control on macOS or
Linux, run this in the example directory with the **original** files.
In PowerShell, repeat the Windows example with `.stable` in place of `.rc`
and `0.10.0` in place of `1.0.0rc1`.

```sh
python3 -m venv .stable
.stable/bin/python -m pip install 'lintlang==0.10.0'
.stable/bin/lintlang --version
.stable/bin/lintlang scan AGENTS.md CLAUDE.md --orchestration --fail-on review
```

## Send feedback

[Search for an existing report](https://github.com/hermes-labs-ai/lintlang/issues)
first. [Report a bug or false positive](https://github.com/hermes-labs-ai/lintlang/issues/new?template=bug_report.yml)
with a minimal fictional input, or [share a test result](https://github.com/hermes-labs-ai/lintlang/issues/new?template=release_feedback.yml)
even if the check passed or setup got in the way. A short comparison helps.

> macOS, Python 3.12, pip. Wrapped example with the review gate.
> 0.10.0 exited 0. RC1 exited 1 with O1 and the corrected pair exited 0.
> Both JSON reports parsed.

Keep raw logs, real paths, prompts, credentials and private reports out of
public issues. Use the [private reporting route](../SECURITY.md) for security
concerns.
