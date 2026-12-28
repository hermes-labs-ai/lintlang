# Contributing to LintLang

Focused fixes, reproducible false positives, disputed findings, and documentation
improvements are welcome. Read [AGENTS.md](AGENTS.md) for repository instructions
and [INTENT.md](INTENT.md) before changing product scope.

## Start with a reproduction

You can [test RC1 in a disposable folder](docs/rc1.md) and share a result
without a checkout or pull request. If a report already covers the same
behavior, add your environment and reproduction there. For a code change,
first reproduce the problem against the installed version or the target
branch, then run the smallest relevant test while you iterate.

## Development setup

Use Python 3.10 or later. Fork the canonical
[hermes-labs-ai/lintlang repository](https://github.com/hermes-labs-ai/lintlang),
clone your fork, and create a focused branch from `main`. From the checkout root,
install the development dependencies into your chosen virtual environment:

```bash
python -m pip install -e ".[dev]"
lintlang --help
```

Keep dependencies and interpreter selection local to that environment. Public
Python functions need type annotations; modules use
`from __future__ import annotations`. Ruff configuration lives in
[pyproject.toml](pyproject.toml). Avoid repository-wide formatting or unrelated
cleanup in a focused change.

## Required checks

Run these from the repository root before opening a pull request:

```bash
pytest -q
ruff check src/ tests/
lintlang scan samples/clean_config.yaml
printf '%s' 'Is it true that X?' | lintlang preflight - --format json
bash evals/sample-detection-rate.sh
```

The designated clean sample must remain clean. The sample-detection script checks
four deliberately broken fixtures and one clean fixture; it is not an external
accuracy benchmark. The preflight example is advisory and should return `NOTICE`,
not a repository scan verdict.

Check packaging as described in [AGENTS.md](AGENTS.md). The `build` frontend is a
separate development tool, not a LintLang runtime dependency:

```bash
python -m pip install build
python -m build
```

This creates local distribution artifacts; it does not publish them. For a
pre-commit integration change, also exercise the hook used by CI:

```bash
pre-commit try-repo . lintlang --files AGENTS.md --verbose
```

CI tests Python 3.10 through 3.14 and checks the first-party Action on clean and
deliberately failing inputs. Optional local coverage is available with
`pytest --cov=lintlang --cov-report=term-missing`. Record any environmental or
pre-existing failure rather than suppressing it.

### Checks that use the base commit

On a pull request, two checks take their own code and settings from the base
commit and finish their setup before the proposed merge is checked out.

| Check | Files read from the base commit |
| --- | --- |
| `full` in [hermes-quality.yml](.github/workflows/hermes-quality.yml) | `.hermes/hermes_gate_runner.py`, `.hermes/gate.toml` and the runtime and dev requirements in `pyproject.toml` |
| Consumer hook step of `test (3.12)` in [ci.yml](.github/workflows/ci.yml) | `examples/pre-commit-index/check.py`, `examples/pre-commit-index/.pre-commit-config.yaml` |

`full` runs Ruff and pytest on the proposed merge without installing it. The
`test` matrix installs the proposed package with its own dependencies. If tests
need a new dependency, `full` fails until the base commit declares it.

Pushes to `main` and manual runs use the revision of that event. To try new
versions of these files before they merge, run them locally with Python 3.11 or
later:

```bash
python .hermes/hermes_gate_runner.py full
python -I -S examples/pre-commit-index/check.py
```

The consumer step installs pre-commit in a dedicated environment using the
range in `ci.yml`. The range matches the current development requirement and
allows new releases within that range. The base Gate's full checks run Ruff
and pytest. Tests that spawn Python need the proposed `lintlang` package.
The job requires `src` to contain only that package directory, with neither
directory symlinked. Review this constraint before adding a second package.

The proposed code and tests still execute on the same machine as the Gate.
Before merging or approving a workflow run from a new contributor, review
changes to workflows, `.hermes/`, `examples/pre-commit-index/`,
`src/`, tests and configuration, including `conftest.py`, `pytest.ini`,
`ruff.toml`, `.ruff.toml` and `pyproject.toml`.

## Pull request expectations

Explain the problem, the bounded change, and the checks actually run. Keep
unrelated behavior, dependency changes, formatting, and release work out of the
patch. Include a minimal reproduction for a bug and identify any intentional
change to a public diagnostic, severity, extraction rule, or exit contract.

Documentation should follow its owning surface: the [README](README.md) provides
onboarding and navigation; focused guides explain tasks; the
[technical reference](llms-full.txt) owns exact behavior and limitations. When
moving documentation, migrate its consistency tests with the content. Do not
restore duplicated README material or remove a behavioral guarantee merely to
make a documentation test pass.

A documentation-only change should not alter scanner behavior. When verification
reveals an existing implementation bug, report it separately rather than silently
expanding the patch. Do not bump versions or publish a release as incidental
cleanup.

## Protect public behavior

Check the [1.x commitments](docs/compatibility.md#stability-in-1x) before
changing an interface. Exercise the caller's path with an example that
fails before the fix and passes afterward. For a CLI change compare exit
status, stdout and stderr separately. Start with
`python -m pytest -q tests/test_public_compatibility.py` for report changes.
When a format evolves, keep an example from an older release so the new
reader cannot silently redefine its own expected input.

Prefer one small example per distinct failure mode. Extend an existing
case when the same check applies to another input. Before removing a
regression test, show where the surviving check catches the same defect.
Keep credit for the original report or contribution in the change record.
For a deprecation, identify the replacement, give a migration example and
name the earliest removal release in the changelog.

For scanner performance work, [reproduce the benchmark](docs/benchmarks.md)
on both revisions and compare the result digests before the timings.
Measure CLI startup or discovery separately if your change affects them.

## Detector and extraction changes

Add positive cases and hard negatives that demonstrate the intended boundary,
including a minimal regression fixture for the reported issue. Update a sample
when the change is user-visible. Test unaffected cases, selected-pattern and
severity behavior, input errors, and relevant JSON/SARIF output. Preserve stable
finding identifiers unless the change explicitly requires a reviewed contract
migration.

For changes affecting baselines, test exact identity and occurrence-count limits;
suggestions must not become rule-wide suppressions. Keep HERM scores independent
of structural findings. Explain limitations in the reference instead of inferring
precision, recall, runtime safety, or provider compatibility from unit tests.

## Report a bug or false positive

Search [existing issues](https://github.com/hermes-labs-ai/lintlang/issues) first.
A useful false-positive report includes:

```text
LintLang version: (output of lintlang --version)
Command: (include paths, flags, filters, and baseline use)
Rule/finding ID: (the specific code, such as H1.6)
Minimal redacted reproduction: (input that still produces the finding)
Expected result:
Actual result: (verdict and relevant diagnostic)
```

Include the invocation directory when paths or baselines matter. Redact secrets,
personal data, and unrelated context before posting; verify that the reduced
input still reproduces the issue. Reports that dispute a finding's usefulness are
welcome even when the detector is behaving as implemented.

For vulnerabilities, follow [SECURITY.md](SECURITY.md), not a public issue. That
policy owns the reporting channel, supported versions, and response commitments.
