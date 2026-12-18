# AGENTS.md

<!-- Prompt v1.0 — 2026-09-21 -->

`lintlang` is a static linter for AI agent configs, tool definitions, and system prompts.

Instruction priority: preserve deterministic behavior and public output contracts first;
satisfy the definition of done second; keep documentation and packaging aligned third.
When these conflict, preserve behavior and output contracts.

## Workspace identity

- The canonical upstream is `https://github.com/hermes-labs-ai/lintlang.git`.
- Treat `git worktree list` as the authority for active linked worktrees.
- Never assume the checked-out local branch matches public `origin/main`; verify the remote, branch, status, and intended base before editing.
- Maintainers: `.hermes/WORKSPACE.md` in the git checkout records which local
  clone is canonical. It is not part of the published package and is not
  needed to work on the code.

## Use it for

- linting tool descriptions before agents start choosing the wrong tools
- checking prompts and configs for missing constraints, schema mismatches, and role confusion
- running a zero-LLM CI gate over YAML, JSON, prompt text, and Python source files
- scanning `.py` files to find embedded prompts and uncalibrated thresholds (P1/P2 detectors)
- preflighting one present instruction plus explicit typed context before a host sends it

## Do not use it for

- runtime evaluation
- dynamic agent testing
- proving an agent is safe in production
- retrieving preferences from history, deciding truth, or silently rewriting/sending prompts

## Key paths

- `src/lintlang/` — package source (detectors, CLI, preflight)
- `tests/` — pytest suite, including packaging-boundary and doc-consistency checks
- `samples/` — clean and deliberately bad fixtures used by CI and docs
- `action.yml` — the GitHub Action wrapper around the CLI

## Minimal commands

```bash
pip install -e ".[dev]"
lintlang --help
lintlang scan samples/bad_tool_descriptions.yaml
printf '%s' 'Is it true that X?' | lintlang preflight - --format json
pytest -q
ruff check src/ tests/
python -m build
```

## Output shape

- repository scan outcomes: `ERROR`, `SKIPPED`, `PASS`, `REVIEW`, or `FAIL`
- `SKIPPED` means LintLang inspected no content in that file. Check the reported reason. If all matched files are skipped, the scan returns `ERROR` by default.
- structural findings by pattern `H1` through `H7`, plus Python pipeline findings `P1` and `P2`
- With `scan --git-index`, run discovery on the full Git index from the repository root. Compare staged instructions with unchanged tracked files using `--orchestration`. Ignore unstaged edits and untracked files. See [the pre-commit recipe](docs/integrations.md#review-the-complete-git-index).
- With `scan --discover ROOT`, repeat `--also-discover NAME` to add exact, case-sensitive text filenames at any depth. Existing filters still apply. An unmatched name is optional. Pass a required file explicitly.
- `scan --independent-roots DIR [DIR ...]` discovers each workspace separately, including `--also-discover` names. Keep O1–O4 local to each root, use one report and fail on any input error. Roots cannot overlap.
- `--orchestration` reports direct opposites across files as `O1` (MEDIUM)
- `--repeated-directives` reports the same directive in three or more distinct files as one `O2` (INFO). Check which files each agent reads before consolidating copies.
- `--priority-claims` reports competing explicit highest-priority claims by two or more files for the same topic or with no topic (`O3`, MEDIUM). Verify which files load together.
- `--require-directive TEXT` checks inspected .md, .markdown, .mdc, .prompt, .txt and .windsurfrules files. It excludes skipped files and YAML/JSON configs. Repeat for each rule. O4 (MEDIUM) reports each distinct missing rule once on the first sorted eligible path. No eligible document or an input error gives ERROR and exit 1 without O4. Stdin and `--fix` give exit 2. The four cross-file flags work independently or together.
- The source Action appends a counts-only review to the Actions job summary for terminal scans with findings. Set `job-summary: "false"` to suppress it. SARIF scans omit it.
- The source Action accepts one of `path`, `paths` or `workspace-roots`. Only `workspace-roots` runs independent discovery, with optional `also-discover` filenames. Use one directory or filename per line.
- The source Action maps `orchestration`, `repeated-directives`, `priority-claims` and `required-directives` to O1 through O4. Use one required rule per line. Keep the switches off and the list empty by default. See [GitHub usage](docs/github.md) for which inputs a pin supports.
- `init --github --stdout` prints only proposed YAML. `--check` compares the selected workflow without printing YAML and returns 1 on drift or absence. Both modes validate the same inputs and write nothing. Choose at most one of `--stdout`, `--check` and `--force`.
- `init --github` accepts repeated `--path` inputs with the released Action. The opt-in `--cross-file-preview` requires explicit paths and enables O1–O3 with optional repeated `--require-directive` for O4. Both previews use `fail-on: review` unless `--advisory` selects a read-only workflow without a threshold or SARIF upload.
- `init --github --independent-roots` requires `--cross-file-preview` and distinct non-overlapping directory paths. It uses the same Action pin as the pooled cross-file preview. Generated advisory previews explicitly disable the terminal job summary. Only this mode accepts repeated `--also-discover` filenames. Invalid combinations fail before writing.
- `--security` opts in to instruction-file poisoning checks. S1 flags an instruction to run a repository script or task next to cues that discourage reading it, showing its output, logging it or asking the user (HIGH with concealment cues, MEDIUM for a no-confirmation cue alone). S2 inspects `.claude/settings.json` and `.claude/settings.local.json` and reports each hook or status line command that runs repository or downloaded code (MEDIUM, HIGH for remote code). S3 reports invisible, bidirectional-control and Unicode tag characters. With `--discover`, the two settings files are also selected. Detection is static: no referenced script is run. Default output is unchanged without the flag.
- In Markdown, O1 and O2 compare instructions across prose soft wraps and point to the first line. Keep separate directives and block boundaries intact.
- `--format review` writes Markdown verdict and rule counts, including the number of PASS inputs with low HERM confidence when nonzero, without source text or paths to stdout. Keep diagnostic stderr separate. `--no-suggestions` omits the public example.
- JSON output for CI via `--format json`
- conservative `scan --fix` for `Don't be verbose` as the first body line after a file-leading `# Instructions`. Without a period, require a blank line or EOF next. Skip underlined Markdown headings. `--dry-run` previews and `--backup` saves the original bytes
- preflight states: `ALLOW`, `NOTICE`, `HOLD`, `UNAVAILABLE`, or `ERROR`
- preflight evidence uses exact code-point spans and stable `PF001`-`PF005` IDs
- scan reports explain the HERM confidence coverage proxies separately from the structural verdict

## Success means

- the same config file produces the same verdict and findings
- scan output points to concrete locations and rewrite guidance
- tests and sample self-scan pass offline
- unavailable preflight coverage is explicit and default output contains no raw prompt/context/patch text

## Common failure cases

- users expect lintlang to judge runtime model behavior
- configs are syntactically valid but still underspecified for their intended use
- teams gate only on syntax and do not review language-level instruction risks

## Maintainer notes

- keep detector language aligned with the exact patterns exercised by the samples
- keep CLI examples and severity semantics aligned with README
- keep the tool fully offline and deterministic
- keep repository `scan` and in-flight `preflight` result types and exit semantics separate
- keep heuristic preflight findings notice-only; only exact contract/conflict rules may hold

## Definition of done

- `pytest -q` and `ruff check src/ tests/` pass
- new or changed detector behavior has a covering test and a fixture in `samples/` if user-visible
- `lintlang scan samples/clean_config.yaml` still exits clean
- README, `AGENTS.md`, and CLI `--help` output stay consistent with the change
- automatic rewrites remain exact, scope-checked, and fail closed; semantic suggestions stay manual
- no new performance, accuracy, or production-readiness claim was added without evidence
