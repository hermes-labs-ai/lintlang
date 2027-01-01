# Changelog

## [Unreleased]

Before you upgrade a blocking check, read
[what can newly fail](docs/guide.md#upgrade-a-check-that-already-blocks).

### Added

- H4.5 reports `@path` imports in `CLAUDE.md` and `CLAUDE.local.md` that load
  nothing, plain paths that start a list item, and broken `../` links.
- H4.5 suggestions list the folders checked and name a file with the same
  name elsewhere in the repository.

### Changed

- A directory scan skips a file that cannot be parsed in three cases: a known
  lockfile name, YAML in which each of several documents has `apiVersion` and `kind`, and
  a file in a `fixtures` or `testdata` folder inside a test folder. Such a file no
  longer fails `--fail-on` or blocks `--write-baseline`. It stays an error when a
  `CLAUDE.md`, `AGENTS.md` or `GEMINI.md` imports it with `@path`, and when its text shows a kagent
  agent or a YAML document before the error holds a prompt, tools or messages with a role, also in a fixture or under a lockfile name.
  LintLang does not look for a prompt, tools or messages in a `pnpm-lock.yaml` or `conda-lock.yml` whose first key is an unquoted
  `lockfileVersion`, `version` or `metadata` in column one, if the text `apiVersion` is nowhere in the file. Only blank lines,
  comment lines and lines with just `---` may come before that key. The terminal, Markdown and JSON reports give the
  reason for a skip, and SARIF names each skipped file. The review and GitLab reports do not name it. With
  them, a warning on stderr gives the number and up to three names. Every other file that cannot be parsed stays an
  error, and so does a file with a value that LintLang rejects.
- One list, taken from each host's documentation, now decides which files an agent
  loads. The directory scan and discovery both use it, and an unreadable file on it
  is an error. Discovery, `--git-index` and the pre-commit hook newly select `CLAUDE.local.md`,
  commands, prompts, workflows, and the rules and subagents of
  Cursor, Gemini, Windsurf and Kiro. Discovery and
  `--git-index` also select settings and hooks. They leave out files that load only
  under a setting or without another file: output styles, agent memories, Gemini's
  `system.md`, and `.windsurf/global_rules.md` beside `.devin/global_rules.md`. A
  directory scan reads those as before. Settings, hooks and TOML files alone still count
  as no match for `--allow-empty`.
- `.cursorrules` is read as an instruction file, like `AGENTS.md`, and no longer as a chat prompt. H2 no longer
  reports "loop until ...", "repeat until ...", "continue until ..." and "repeat as many times ..." there. After an
  unpaired double quote on the same line, as in `On a 27" screen, keep trying until it works`, it also no longer
  reports "keep trying until", "keep on trying until", "retry until", "retrying until", "try again until",
  "retry", "retrying" or "try again" with "as many times", "do not stop until", "don't stop until" and "continue indefinitely". H4 no longer reports a long prompt without a
  context boundary there, and H5 no missing priority order and no number of negatives. A check that names the file
  can pass now. As in 1.0.1, H2 still reports
  "loop over" or "loop through" something "forever", "indefinitely" or with a similar word there, also where the
  text only describes or warns about such a loop. Other instruction files do not report it, as before.
- `.cursorrules` is always read as text. 1.0.1 read it as data when it was valid JSON or YAML, such as a heading
  with a list. That was an input error, and now it can pass. A `system_prompt` or `tools` key in it has no meaning any more.
- A directory scan reads `.windsurfrules` and `.cursorrules`. A line there can now satisfy
  `--require-directive`. A caller of
  `scan_directory` that passes its own `extensions` still gets only those.
- A folder named `build` or `dist`, or a file named like a security policy or a
  license, is no longer left out where an agent loads it, for example
  `.claude/agents/security-review.md`. The terminal report counts the project
  documentation a directory scan leaves out for its name. `--show-all` lists every
  skipped file and every build, dependency or cache folder that was not opened, also
  when nothing was inspected.
- The report on a `.mcp.json` says what the file holds: a list of servers, an empty
  list, or a problem that stops Claude Code from using it, such as a `url` without a
  `type`, a comment, a trailing comma or `NaN`. The problem is a note and fails no
  scan. Exit codes are as in 1.0.0: a scan in which nothing was inspected exits 1, also for a
  `.mcp.json` alone, unless you pass `--allow-uninspected`.
- The GitHub Action refuses a `sarif-file` that exists, unless the whole file is an
  earlier LintLang report. It checks this before the scan, so no input can be
  overwritten, also when the scan stops early. It refuses a symbolic link too.
- Discovery reports a Claude Code subagent with unreadable front matter or an
  invalid name as an error, and one without a description as H1.1. It used to
  omit them without a message. Front matter that is not strict YAML but that
  Claude Code loads, such as a description containing `: `, is now scanned. Plain
  values follow YAML 1.2, as in Claude Code, so `name: on` is text.
- Findings about a subagent call it a subagent. Baselines recorded with the earlier
  wording still apply.
- H1.7 no longer applies the 1,024-character Agent Skills limit to Claude Code
  subagents, which have no documented limit for one description.
- H4 no longer reports the description of a skill, rule or agent as a "long
  system prompt with no context boundary markers". Descriptions that demand
  unlimited retention are still reported.
- H5 no longer reports ambiguous conditionals ("if needed", "when possible") in
  the body of a Markdown instruction document. The findings were LOW, so verdicts
  and `--fail-on` exit codes do not change. The phrase is still reported beside a word on a
  short list for approvals, deletions, payments and messages, as in "Approve the payment
  if needed", and where a step drops or truncates a database or table, or grants or
  revokes access. Risky steps in other words, such as "force push if needed", are no longer reported.
  Prompts and descriptions are checked as before.
- `--orchestration` (O1) finds "Always run the tests" against "Never run tests".
  It ignores an article after an everyday word, and bold and code marks within one line. It ignores capital letters and simple
  plurals only when both actions use everyday words, so `npm test` is not `npm tests`
  and `PATH` is not `path`. New
  O1 findings can appear on upgrade and are MEDIUM, so `--fail-on review` blocks on
  them. Exact matches keep their locations and baseline fingerprints.
- O1 no longer compares files that cannot apply to the same project files: the `AGENTS.md`
  or `CLAUDE.md` files of sibling folders, path-scoped rules with separate paths (a
  name with a backslash counts as every name), and two separately loaded
  skills, subagents or commands. A Claude Code subagent is compared with the skills
  in `.claude/skills` that it preloads, except a skill that only a person can start,
  and both with the memory that its `memory` setting loads. A memory in the home folder is not
  compared when the project is outside that folder. An `@path` joins two files only where Claude Code
  loads it, not in code or a comment. Of Devin's two
  `global_rules.md` files only the one Devin loads counts, so the two are not compared.
- H4.5 reports a missing path at LOW instead of MEDIUM when it is in an installed
  package, when the words beside it name another repository without its owner, and
  when a command in the document or a checked-in template creates it. LOW does not
  fail `--fail-on review`.
- The compact terminal report says how many LOW and INFO findings it leaves out and
  how to see them.

### Fixed

- H4.5 checks a link's target and no longer its text. It stays silent when the
  words beside the path ask whether it exists or name another repository by
  a link or as “the `owner/name` repository”, when a `.gitignore` file in the repository ignores it, when it holds a date placeholder
  such as `YYYY-MM-DD`, and when it is in a submodule. Letters may follow a date with a full year, as in
  `YYYY-MM-DDUTC`. A form without a year, such as `MM-DD`, must stand alone.
- O1 no longer reports two commands that differ only in spaces inside quotes, also after an
  option such as `-m`.
- H5 no longer asks for a priority order or for fewer negatives in `CLAUDE.local.md`, commands, prompts,
  workflows and the other files an agent loads when they open with "You are". Other checks are unchanged.
- A TOML agent file, such as `.codex/config.toml`, is skipped with a reason, also on standard input. A scan of
  only such files used to pass and now exits 1, unless you pass `--allow-uninspected`.
- A long line of repeated words no longer slows the scan down.

## [1.0.1] - 2026-12-31

No detector changed. Scan findings match 1.0.0.

### Fixed

- `lintlang init --github` writes a workflow that runs the v1.0.0 Action
  instead of v0.10.0. With `--cross-file-preview` it uses the same release
  instead of an unreleased commit from before 1.0.0.

### Upgrading

- `init --github --check` exits 1 for a workflow generated by an earlier
  version. Review the new file with `--stdout`, then replace the old one with
  `--force`. Hand edits are not merged.
- Workflows generated with `--advisory` now set `job-summary: "false"`, so
  they keep reporting to the job log only.

### Documentation

- Show `--orchestration` beside the first README command, with what it
  compares and its limits.

## [1.0.0] - 2026-12-31

The [1.x compatibility commitments](docs/compatibility.md#stability-in-1x)
start with this release. Compare exit status and findings on the same
inputs before changing a blocking gate.

### Upgrading from 0.10.0

- Scan staged instructions with `--git-index` or separate workspaces with
  `--independent-roots`. Add exact discovery names with `--also-discover`.
- O1 can find opposite instructions across ordinary Markdown soft wraps.
  Use `--repeated-directives`, `--priority-claims` or `--require-directive`
  to check for O2, O3 or O4. All four checks are opt-in.
- Use `--format review` to share counts without source text or paths.
  Use `--show-all` for the detailed terminal report.
- Check H2 retry findings, Python P1 baselines and SARIF and GitLab report
  locations before changing versions. A large integer threshold that an
  older baseline rounded can reopen for review.
- Keep the previous environment, integration pins and baseline together
  until the comparison passes. Separately released adapters can pin a
  different scanner version.

See the candidate entries below for individual fixes and contributor credits.

## [1.0.0rc2] - 2026-12-31

- Start with a compact terminal summary. Use the existing `--show-all`
  option for all findings, evidence and confidence details (#503).
- H2 recognizes an immediate limit such as “Retry until the request
  succeeds. Stop after 2 attempts and report the error.” A limit that
  applies only in test mode still triggers H2 (#470). A standalone
  status such as “The controller will retry until the volume is attached.”
  no longer triggers this warning (#503).
- Python P1 keeps integer thresholds at or above 2⁵³ exact. Values wider
  than 2,048 bits display in hexadecimal. Review [older baseline matches](docs/baselines.md)
  against the original code before accepting a reopened finding (#472).
- Resolve native Windows paths for SARIF and GitLab Code Quality.
  A contributor reported the problem, supplied the fix and tested
  Windows drive aliases. See
  [how to capture JSON in PowerShell](docs/guide.md#work-with-scan-results).
- Run the [preflight context example](docs/preflight.md) from the
  repository root (#504). The [GitHub discovery example](docs/github.md#check-a-repository-without-choosing-paths)
  summarizes verdict counts and fails on input errors (#503).
- Support PyYAML 6.0.5 alongside 6.0.3 and 6.0.4 (#476).

## [1.0.0rc1] - 2026-12-26

[Try the release candidate](docs/rc1.md) alongside stable 0.10.0. Review the
[1.x compatibility commitments](docs/compatibility.md#stability-in-1x) before
changing a blocking check.

### Added

- Check repeated directives (O2), competing priority claims (O3) and required
  instructions (O4) across files. These checks are opt-in, as is O1.
- Scan staged instructions against the full Git index with `--git-index`.
  Use `--independent-roots` to keep comparisons within each workspace and
  `--also-discover` to include exact filenames during discovery.
- Share counts with `--format review`. Preview generated GitHub workflows
  with `init --github --stdout` or detect drift with `--check`.
- The Action supports independent workspaces, cross-file inputs and terminal
  job summaries. Default generated workflows retain the stable Action pin.

### Changed

- Discovery recognizes Codex overrides. O1 compares instructions across
  Markdown soft wraps. CI reports can identify both sides of a conflict.
  Recheck existing thresholds and GitLab fingerprints before switching.
- H2 distinguishes more retry triggers from limits. Skill checks reject
  duplicate authored YAML keys and misnested selection fields.
- `scan --fix` leaves ambiguous continuations and underlined headings intact.
  Long-running scanners refresh tracked paths between scans.
- SARIF reports the package version in `driver.version` and its SemVer
  spelling in `driver.semanticVersion` (`1.0.0-rc.1` for this candidate).

### Contributors

Thanks to @anhnt256 for testing color suppression in multi-file summaries
(#380) and @Weverton-Correia for the Brazilian Portuguese quickstart (#451).
The integration history also includes @zhuzihao127-pixel’s H5 work
(#263, #272) and @SamDevlab’s stdin validation (#259).

## [0.10.0] - 2026-12-13

### Added

- Opt in to O1 with `--orchestration` to compare direct instructions across
  files. The check distinguishes quoted examples from live instructions.
- Discovery includes Claude Code subagents and Kiro steering files. Tool
  checks now inspect descriptions in MCP output schemas.
- GitHub Action users can select multiple roots, set a minimum severity and
  supply CI exclusions. SARIF rule descriptors link to repair guides.
- The VS Code bridge and scanner negotiate editor protocol 1. Upgrade the
  extension to 0.9.4 before updating its scanner. OpenCode and Herdr check
  compatibility independently of the version used in install examples.
- Read [the integration contracts](docs/compatibility.md) for exit status,
  inspection gaps, report fields and baseline behavior.

### Changed

- Python inputs require UTF-8 and accept a single leading BOM. Invalid
  bytes are reported even inside comments. Tool locations follow individual
  literals and long prompts with a shared prefix retain their distinct checks.
- PyYAML 6.0.3 and 6.0.4 are supported. The first YAML merge source wins
  across both versions. Oversized source maps omit uncertain coordinates.
- Thanks to @ZeyanAhmadButt (#235, #236), @SamDevlab (#259),
  @dongheun89 (#252, #253), @VfourTwenty (#257), @RishabhBaghel8959 (#246)
  and @imshah-id (#245) for their contributions.

### Fixed

- Baseline scans reject conflicting interpretations of one file through
  different aliases. Explicit aliases no longer suppress discovery of a
  distinct interpretation. Bare `SKILL.md` paths receive directory-name checks.
- Directory walks skip nested Windows junctions while preserving explicitly
  named junction roots.
- Automatic rewrites respect read-only inputs and publish complete backups
  without overwriting an existing backup. On POSIX, backup creation uses
  owner-only permissions and requires hard links or a supported exclusive rename.
- H4 recognizes additional instructions to carry state between requests. H6
  recognizes qualified output requests such as “Produce a single JSON object.”
  Both distinguish common example and prohibition lists from direct instructions.
- H7 matches parallel function and custom calls to their responses. The scanner
  no longer interprets those calls as tool definitions.
- Repository scans report traversal failures and reject ambiguous virtual
  filenames. Structured input parsing preserves quoted text in commented JSON
  and reports invalid Unicode escapes. Scans of Markdown rule files preserve
  colon-delimited prose.
- Legacy `.windsurfrules` files participate in local discovery. File and
  directory scans accept mixed-case extensions.

## [0.9.1] - 2026-12-13

### Fixed

- Limit work on unusually long YAML numbers in configurations and Markdown
  front matter. Inputs above the parser limit generate an input error.

### Release integrity

- Verify the hash-locked build toolchain and preserve published file digests
  on retries. The wheel and source distribution carry GitHub build
  attestations and PyPI publisher provenance.

## [0.9.0] - 2026-12-04

### Added

- The instruction-content detectors now read MCP tool descriptions, tool
  parameter descriptions, and skill front-matter descriptions, screening
  each one as its own prompt segment instead of only screening system
  prompts. Findings are located at `tool:<name>.description`,
  `tool:<name>.parameters.<path>.description`, or `skill.description`. A
  tool description can now produce an instruction-content finding. Screening runs in the
  default pattern selection: on 45 real MCP server manifests (1,405
  tools), 0.14% of tools received a description finding and none was
  CRITICAL or HIGH.
- Discovery (`--discover`, and the recognized-instruction definition the
  pre-commit hook and integrations share) now recognizes `.mcp.json` and
  `mcp.json` as instruction inputs, so an MCP configuration is scanned
  without being named explicitly; a directory holding only an MCP
  configuration no longer reports "matched no eligible input".
- Discovery now recognizes Cursor rule files by their `.mdc` extension
  anywhere in the tree, not only under `.cursor/rules/`. Rule collections
  that keep the same files under other roots are now scanned: the largest
  public collection keeps its 257 rules under `rules/`, and discovery
  previously found none of them.

### Changed

- The PyYAML requirement is now `>=6.0.3,<6.0.4`. PyYAML 6.0.4 changed
  YAML merge-key semantics, composing a merge list second-wins where the
  specification is first-wins; the requirement stays bounded until the
  loader owns its merge semantics.

### Fixed

- H4.5 judges whether a referenced path exists against the repository's
  tracked tree when git can list it, not only against the files a partial
  checkout (sparse clone, CI export) materialised on disk, so a tracked
  file the checkout never wrote out is no longer reported missing. When
  the tracked tree cannot be listed, the finding says the path "is not
  present in this checkout" rather than claiming it does not exist.
- H4.5 no longer reports a referenced path when the document itself
  supplies where it resolves or why it is not a lookup: a working
  directory the document names, a sibling skill the sentence attributes
  the path to, a creation verb that makes the path an output (including a
  path whose contents follow in a fenced block), an example marker or an
  "or similar" hedge in the sentence, several locations offered for one
  file, a path the section fetches from a parameterised remote
  repository, or the same path offered in two casings as alternative
  spellings of one file, where one exists.
  References in none of these classes report exactly as before.
- A file a directory scan or `--discover` run sweeps in but cannot parse
  no longer aborts the scan: the file is reported as an input error (an
  `ERROR` verdict on that file) and the rest of the repository scans
  normally and produces its verdicts. Files the user named keep the fatal
  input-error channel, and a swept-in parse error still fails the run
  under `--fail-on`, under `--write-baseline`, or when no file in the
  scan could be inspected at all.

## [0.8.4] - 2026-11-25

### Fixed

- H4.5 resolves a referenced path from every directory between the document
  and the repository root, both included, so a nested `pkg/.claude/CLAUDE.md`
  that names `src/index.ts` for `pkg/src/index.ts` is no longer reported.
  Nothing above the repository root is read, and which directories anchor a
  path is unchanged.
- H4.5 treats a camelCase `your` placeholder (`src/lib/db/yourModule.ts`,
  `src/YourComponent.tsx`) like the existing `your_`/`your-` placeholders.
  Real names such as `yourself.ts`, `barChart.tsx` and `MySQLClient.ts` are
  still reported when missing.
- H4.5 no longer checks a referenced path that would leave the repository
  through a `..` segment (`src/../../x.txt`) or a symlink. Before, such a
  path was reported only when the file outside the repository was absent, so
  the scan output disclosed which files exist outside it, for example on a CI
  runner.
- H1 findings on a command, sub-agent or Cursor rule without a `name:` key
  name the file (`Skill 'review' ...` for `.claude/commands/review.md`)
  instead of `Skill 'this file' ...`. Baseline entries for these findings
  must be regenerated.
- `.lintlangignore` and `--exclude` patterns ending in `/` (`charts/`) now
  filter everything below that directory, and a leading `/` anchors a pattern
  to the scan directory, as in `.gitignore`. Before, both forms silently
  matched nothing, so a Helm chart listed as `charts/` was still scanned and
  its templates failed the run as YAML input errors.
- H1.7 and H1.9 messages now cite the sources that set their limits: the
  Agent Skills specification and VS Code (H1.7, H1.9) and `gh skill publish`
  (H1.9). H1.9 notes that Claude Code supports a differing name. Severities
  are unchanged. Baseline fingerprints include message text, so existing
  H1.7/H1.9 baseline entries no longer match: write a fresh baseline to a new
  path with `--write-baseline` and review it before replacing the old one.
  GitLab Code Quality fingerprints also include message text, so expect a
  one-time resolved-and-new pair for each H1.7/H1.9 finding in merge request
  widgets.
- The Claude Code hook no longer tells the agent that lintlang "is not
  available" when a usable lintlang is installed but answered `--version`
  late (a 3-second limit, easily exceeded on a busy machine), or when only
  an older version is installed. The message names what each candidate
  reported.

## [0.8.3] - 2026-10-20

### Added

- Project instruction discovery now includes `.cursor/rules/*.mdc` files,
  including the pre-commit integration path. Contributed by
  [@Soham-o](https://github.com/Soham-o) in
  [#170](https://github.com/hermes-labs-ai/lintlang/pull/170).
- The shipped framework fixtures now document CrewAI backstory extraction and
  explicit coverage errors for short CrewAI role/goal and root AutoGen-style
  `system_message` shapes. Added in
  [#167](https://github.com/hermes-labs-ai/lintlang/pull/167).

### Changed

- Claude Code and Cursor plugin metadata, setup guidance, real scan output,
  integration examples, and measured-scope documentation were refreshed in
  [#169](https://github.com/hermes-labs-ai/lintlang/pull/169) and
  [#172](https://github.com/hermes-labs-ai/lintlang/pull/172).
- Development compatibility now accepts Ruff 0.16.1 through the 0.17 series.
  Updated in [#175](https://github.com/hermes-labs-ai/lintlang/pull/175).

### Fixed

- Common ASCII-heavy, NUL-dense BOM-less UTF-16 and UTF-32 inputs no longer
  decode as NUL-laden UTF-8 and silently produce a clean scan. The parser
  checks a bounded 8 KiB prefix and rejects inputs at 20% or greater NUL
  density with conversion guidance, while preserving sparse-NUL UTF-8. This
  is a bounded input-integrity guard, not universal wide-encoding detection.
  Named files, directory scans, standard input, and every report format share
  the explicit input error. Reported in
  [#168](https://github.com/hermes-labs-ai/lintlang/issues/168); fixed by
  [@yunaremaia](https://github.com/yunaremaia) in
  [#179](https://github.com/hermes-labs-ai/lintlang/pull/179) and refined in
  [#180](https://github.com/hermes-labs-ai/lintlang/pull/180).
- Invalid YAML tool names now preserve more precise path and field context in
  their diagnostics. Contributed by
  [@Soham-o](https://github.com/Soham-o) in
  [#174](https://github.com/hermes-labs-ai/lintlang/pull/174).

## [0.8.2] - 2026-09-30

### Added

- A Simplified-Chinese quickstart (`docs/zh-CN/`) with a drift guard keeping
  it in step with the English docs. Added in
  [#156](https://github.com/hermes-labs-ai/lintlang/pull/156).

### Changed

- **Breaking:** the GitHub Action's `fail-on` input now defaults to empty,
  making the workflow advisory: it reports findings but only fails on input
  errors, matching the CLI and pre-commit hook defaults. Workflows that relied
  on the previous blocking default must set `fail-on: fail` (or
  `fail-on: review`) explicitly to keep enforcing; the change takes effect when
  you move the `uses:` ref to this release. The Action only passes `--fail-on`
  to the CLI when the input is non-empty, and the input is now
  whitespace-trimmed. Shipped in
  [#149](https://github.com/hermes-labs-ai/lintlang/pull/149).
- `skills/lintlang/SKILL.md` (previously the Pi-only skill) is now a
  host-neutral agent skill: it resolves a runner — installed CLI first, then a
  pinned `uvx` release (fetched on a cache miss), then a pip install line —
  and walks through auditing an instruction file with the deterministic
  scanner. Verified against this release. Replaced in
  [#154](https://github.com/hermes-labs-ai/lintlang/pull/154).

### Fixed

- Scanning a UTF-16 or otherwise non-UTF-8 file no longer fails with a bare
  `UnicodeDecodeError`: the message now says LintLang reads UTF-8, names the
  detected encoding shape, and tells you to save or convert the file as UTF-8.
  The improved decoding is shared by the file and standard-input paths, so
  piped input gets the same hint instead of a generic read failure. Reported by
  [@roli-lpci](https://github.com/roli-lpci) in
  [#151](https://github.com/hermes-labs-ai/lintlang/issues/151) (labeled
  `good first issue`); fixed by [@flypov](https://github.com/flypov) in
  [#153](https://github.com/hermes-labs-ai/lintlang/pull/153).
- `lintlang scan --fail-under` now validates the threshold as a finite float
  in the inclusive range `[0, 100]` before scanning. Previously `nan`,
  negative, and `-inf` values were accepted and silently disabled the score
  gate (exit 0 on a clean fixture), while `inf` and values above 100 made the
  gate always fail with a confusing "below threshold" message. Invalid values
  now exit 2 with a clear argparse error. Reported in
  [#150](https://github.com/hermes-labs-ai/lintlang/issues/150); fixed in
  [#160](https://github.com/hermes-labs-ai/lintlang/pull/160).
- The Claude Code plugin bundle manifests track the scanner release:
  manifest versions are asserted equal to `lintlang.__version__` by a new
  regression test, so a bundle can no longer silently ship a stale version.
  The bundle also moved the hook's runner check from an exact `==` pin to a
  `>=` minimum-version gate, so a deliberately newer installed scanner is
  accepted instead of refused. Fixed in [#148](https://github.com/hermes-labs-ai/lintlang/pull/148).

## [0.8.1] - 2026-09-29

### Fixed

- Markdown front matter is now read as skill selection metadata only on
  explicit selection-definition paths: a file named `SKILL.md`,
  `.claude/agents/*.md`, `.claude/commands/**`, and `.cursor/rules/*.mdc`.
  Previously, any Markdown file with a `description:` key was treated as a
  skill at any path (H1.8 on ordinary docs pages), and any `name:` key under
  a `skills/`, `agents/`, or `commands/` directory triggered H1.1 — including
  a skill's own `assets/`, `references/`, and example files. Directory scans
  also include Cursor `.mdc` rules now. Reported with reproduction, controls,
  and boundary analysis by [@armelhbobdad](https://github.com/armelhbobdad)
  in [#143](https://github.com/hermes-labs-ai/lintlang/issues/143); fixed in
  [#145](https://github.com/hermes-labs-ai/lintlang/pull/145).
- The `llms-full.txt` gate sentence now documents the narrowed boundary:
  front matter is selection metadata only on the paths above.

## [0.8.0] - 2026-09-27

### Added

- Native GitLab Code Quality output through `lintlang scan --format gitlab`,
  with repository-relative locations, stable fingerprints, and a CI example
  for merge requests and the default branch. Incomplete reports fail explicitly
  instead of hiding findings behind a successful export.
- Parser-backed source locations for structured prompts, tools, schemas, and
  messages, plus source spans for whole-prompt checks. The shared provenance
  also improves existing terminal, JSON, and SARIF reports.

## [0.7.1] - 2026-09-23

### Fixed

- `lintlang init --github` and the maintained Code Scanning examples now pin
  the released v0.7.0 Action commit. Existing generated workflows remain
  untouched unless their owners rerun the initializer with `--force`.
- Dev Container Feature 1.0.1 defaults to the published LintLang 0.7.0
  package, including the installer fallback. Current setup guides point to
  these corrected release routes.

## [0.7.0] - 2026-09-23

### Added

- A conservative `lintlang scan --fix` path for instruction documents applies
  a bounded in-place rewrite and declines files without a leading instruction
  section or edits that would introduce an example. Use `--dry-run` to preview
  without writing or `--backup` to preserve the original bytes before writing;
  automatic repair is not a safety verdict.
- HERM confidence output now names its coverage drivers, so a low confidence
  label can be traced to missing or sparse evidence rather than read as a
  detector accuracy measurement.
- Native distribution entry points now include an on-demand Pi scan skill,
  a GitHub Copilot CLI audit skill, and Cursor marketplace packaging for the
  portable Claude Code audit skill. Each invokes the standalone scanner on
  selected files; none scans a whole host session or proves runtime behavior.
- A Dev Container Feature installs an exact LintLang release in an isolated
  environment. Its default remains the published `0.6.0` package until the
  0.7.0 package is available; the version option can select a later release.
- A second Agent Plugins 1.0 manifest at the Claude Code plugin root makes
  its existing skill discoverable by hosts using that format. The automatic
  Claude Code hook remains a separate surface.

- Tool definitions are found by shape, wherever they sit. Previously only a
  root `tools`/`functions` list of `name` + `parameters`/`input_schema` objects
  was read: a root JSON array was an input error, and MCP `inputSchema` tools,
  `mcpServers.<server>.tools`, vendor keys such as VS Code
  `contributes.languageModelTools`, name-keyed tool maps and Gemini
  `functionDeclarations` scanned `PASS` with nothing inspected. See "Supported
  formats and extraction" in `llms-full.txt` for the exact signatures and the
  hard negatives (SBOMs, JSON Schema, OpenAPI, lockfiles, pipeline templates).
- Every result reports what it inspected (`Inspected:` line; `inspected` in
  JSON). A file with nothing to inspect is `SKIPPED` with its reason, never
  `PASS`. A scan in which every file was skipped, and a named file whose
  tool-like objects could not be read, exit 1; `--allow-uninspected` opts out.
  JSON also gains `not_inspected`, `skipped`, and a per-finding `line`.
- Markdown files are instruction documents, not chat system prompts. YAML front
  matter with `name`/`description` is read as skill metadata: H1.1/H1.2 on the
  description, H1.7 (over 1024 characters), H1.8 (no "when to use"), H1.9 (name
  invalid or different from the `SKILL.md` directory). Front matter is no longer
  linted as body prose.
- H4.5: an instruction document references a project file that does not exist.
- Findings in text files carry their line number (terminal `file:line`, JSON
  `line`, SARIF region) and quote the whole offending line.
- `--show-all`; the terminal otherwise shows five findings per code and counts
  the rest. Clean and skipped files in a multi-file scan are summary rows.

### Changed

- Terminal scans on a TTY end with one dim package-version and repository
  pointer. Redirected output, JSON, Markdown, and SARIF omit the pointer.
- `lintlang init --github` now generates a workflow pinned to the v0.6.0
  Action commit. Existing generated files are reported as different and are
  not overwritten without `--force`.

- Concrete short tool descriptions no longer fail solely on length. One-sided
  tool-description containment respects distinct input property schemas.
- Parameter descriptions are not required to repeat explicit scalar schema or
  tool-description context. Unexplained parameters still produce H3 findings.
- Server manifest instructions no longer inherit host-agent shape requirements.
  Unresolved localization keys are disclosed as uninspected text, and skill
  source catalogs are skipped with an explicit reason.

- The chat-prompt shape heuristics no longer run on Markdown instruction
  documents: H5 instruction count without priority ordering, H5 negative
  density, H6 missing output format, H6 missing version marker, H4 missing
  boundary vocabulary. Those generic prompt-shape notices did not identify a
  specific sentence to repair in an instruction document. They still run on
  `.txt`/`.prompt` files and config system prompts.
- H1.3 no longer treats get/set/run/execute/use/make as vague verbs. One-sided
  H1.6 needs a shared domain term and the same leading verb. H1.4/H1.5/H1.6
  compare within one tool container. H3 ignores unions of scalar types.
- Python: a string is extracted as a prompt when the code uses it as one;
  docstrings, help text, log and exception messages are not prompts. P2 is LOW
  (over 500 characters) / INFO instead of MEDIUM / LOW, and the version-marker
  note does not apply to extracted literals. A Python tool's schema is counted
  as inspected only when it is a literal object; dynamic schema expressions are
  retained as coverage notices rather than silently treated as empty schemas.
  Python test files excluded during directory walks now appear as explicit
  SKIPPED results instead of disappearing from the reported coverage.
- Baselines: evidence is part of a finding's fingerprint and H2/H4/H5 evidence in
  text files is now the whole line, so such entries recorded by 0.6.0 resurface
  once and need re-recording.

### Added (earlier in this cycle)

- On-demand `lintlang-audit` skill in the Claude Code plugin
  (`integrations/claude-code/skills/lintlang-audit/`), plugin version `0.2.0`.
  It audits the file a user names, resolving the released CLI from `PATH` or
  through `uvx --from lintlang==0.6.0`, so it needs no checkout of this
  repository. Previously the plugin shipped only the automatic `PostToolUse`
  hook, which covers just the file Claude Code has already changed; there was
  no way to ask for an audit. The two surfaces are separate: the skill is not
  a hook, and the plugin README and manifest descriptions now say so.
- `lintlang scan --discover [ROOT]` opts in to repository discovery of
  recognized agent-instruction files anywhere under `ROOT` (default `.`):
  `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `SKILL.md`, `agent.yaml`/`.yml`/
  `.json`, `.github/copilot-instructions.md`, and `*.instructions.md` under
  `.github/instructions/`, matched case-sensitively at any depth — that
  directory's documented spelling, so a README or a scratch note kept beside
  the real instruction files is not scanned as one. Editor and host layouts
  (`.cursor/rules`, `.claude/agents`, `.windsurfrules`) are known omissions,
  not discovery targets; pass such a file as an explicit argument. Symlinks
  are not followed, as in a directory scan, but a recognized instruction file
  skipped for that reason is now named on stderr instead of silently dropping
  out of the scanned set; an excluded one is not reported. Explicit
  file arguments remain canonical; `--discover` unions its discovered set
  with them, deduplicated. `--exclude` globs and a repository's
  `.lintlangignore` filter discovered files exactly as they filter a directory
  scan, so a repository that keeps deliberately broken instruction fixtures can
  keep them out of its own repository-mode gate. Generic directory scanning
  (`lintlang scan <dir>`) is unchanged and keeps its own broader,
  extension-based sweep.
- `lintlang scan - --stdin-filename <virtual-path>` scans exactly one document
  from standard input. The virtual path drives parsing (including `.py` AST
  extraction), reported locations, JSON/SARIF identity, and baseline matching;
  the path itself is never opened. `-` without `--stdin-filename`, more than
  one `-`, `--stdin-filename` without a `-` input, and `-` combined with
  `--discover` are all rejected with a usage error (exit 2). One invocation
  takes one unambiguous source of files: a generator scans what it generated, a
  repository gate scans the repository. Released 0.6.0 rejected a bare `-` as a
  missing file (exit 1), so a wrapper that branches on that exit code sees 2
  instead.
- `lintlang init --github` also recognizes a root `SKILL.md` as an automatic
  candidate, checked last in the existing detection order so no previously
  auto-selected repository changes which file it picks. An explicit `--path`
  still wins over every candidate.

### Changed

- **A scan that inspects zero files is an input/coverage error on every
  channel.** Released 0.6.0 already exited 1 for it and said so on stderr
  (`Error: No files were successfully scanned.`) and in SARIF, which reported
  `executionSuccessful: false` with an `LL_INPUT_ERROR` notification but no
  `ERROR` result; JSON alone still printed `[]`, so the JSON report
  contradicted the process status. The scan now exits 1 with a matching
  `ERROR` result on every output channel (terminal, JSON, SARIF). New
  `--allow-empty` is the opt-out for a caller that intentionally scans an
  input that may sometimes be empty: it exits 0 with a stderr note, `[]` for
  JSON, and an empty SARIF run reporting `executionSuccessful: true`. Report
  and exit status now agree in both directions. An interim change on `main`
  after the 0.6.0 tag made a zero-file scan exit 0; it was never released, so
  no published version behaved that way and an upgrade from 0.6.0 sees only
  the added channels and the new flag. The first-party GitHub Action runs the
  same CLI over its `path` input, so a path that inspects zero files now fails
  the step with exit 1; the Action exposes no input that forwards
  `--allow-empty`, so a workflow that needs the opt-out has to call the CLI
  directly. `--write-baseline`'s pre-existing empty-scan error, which already
  refused to write a baseline, is unchanged.
- **Breaking: the pre-commit hook now consumes pre-commit's own changed-file
  selection instead of a hard-coded path.** `args: [AGENTS.md]`,
  `pass_filenames: false`, and `always_run: true` are gone from
  `.pre-commit-hooks.yaml`; the hook now declares a conservative `files:`
  regex matching exactly the recognized instruction set above, so it fires
  only on changed files that are themselves agent instructions, across
  however many such files changed in one commit. A repository that relied on
  the hook always running regardless of which files changed should instead
  run `pre-commit run lintlang --all-files`. Reproducing the exact old
  single-path behavior takes all three settings in its own
  `.pre-commit-config.yaml` — `args: [AGENTS.md]`, `pass_filenames: false`,
  and `always_run: true` — because pre-commit appends the changed filenames
  after `args`, so `args:` alone adds a fixed path rather than replacing the
  selection. The pre-commit guide now states that consequence and the
  advisory default it sits next to: without `--fail-on`, a FAIL verdict does
  not block the commit, because the scan exits 0 whatever it found and only
  an input error is nonzero.
- **Behavior change: `--exclude` and `.lintlangignore` globs are now anchored
  and translated correctly.** The previous translator rewrote the pattern by
  sequential string replacement and matched it unanchored, with two
  consequences: `**/` became a mandatory rather than an optional path segment,
  so `**/*.md` matched `docs/a.md` but not a root-level `a.md`; and any
  pattern matched anywhere in a path, so `docs/**` also excluded
  `notdocs/a.md` and `*.md` also excluded `myfoo.md.bak`. Both are fixed.
  Following gitignore, a pattern containing no `/` still matches at any depth,
  so `CHANGELOG.md` and `*.md` keep excluding nested files. A repository whose
  exclusion happened to depend on the over-broad matching will now scan those
  previously skipped files. The same translator backs `--discover` filtering.
- H5's per-negative-instruction LOW notices
  (`Negative instruction '…' could be reframed positively.`) are removed. The
  aggregated MEDIUM density finding for a prompt with many instructions and no
  explicit priority ordering is unchanged.

### Fixed

- Direct-format tool entries with a non-string `name` now produce a located
  input error instead of an internal attribute error. The result remains
  `ERROR` with exit code 1.
- H2 no longer treats a finite `loop over` or `loop through` instruction as
  indefinite without an explicit continuation term. H4 no longer treats a
  domain invariant such as `Always maintain backward compatibility` as
  cross-context memory. Their actual unbounded and memory-carrying forms
  remain findings; a file whose only HIGH or CRITICAL findings were these
  false positives can now move from FAIL to REVIEW or PASS.

- **Verdict change, in both directions.** H2 no longer reports an
  unbounded-behavior phrase that the prompt forbids. `Do not continue
  indefinitely; stop at the first terminal result.` was reported as
  `Unbounded continuation` (CRITICAL) and scanned FAIL; it now carries no H2
  finding. One guard covers every H2 unbounded-behavior phrase (`keep trying
  until`, `retry until`, `loop until`, `loop over` / `loop through`,
  `continue until` / `continue indefinitely`). The negator (`never`, `do not`,
  `don't`, `should not`, `must not`, their contractions, and `cannot` /
  `can't` after a subject) must sit directly on the phrase, with at most two
  adverbs from a closed list between them. A file whose only CRITICAL findings
  were such prohibitions now scans REVIEW or PASS. The guard replaces the
  narrower negation check that `retry until` has had since 0.6.0 and is
  stricter than it: a `never retry until …` that carries a trailing condition
  (`unless`, `if`, `when`, `except`), is asked as a question, is doubly
  negated, or is split from the phrase by a tab or a blank line is now
  reported where 0.6.0 was silent, so a file relying on one of those forms
  can move to FAIL. An interrupted or delegated prohibition (`Do not, under
  any circumstances, …`, `Do not let the agent …`) is still reported; put the
  negator directly on the phrase. A stop condition in a clause coordinated
  after the prohibition — `Do not continue indefinitely and stop when the queue
  drains.` — does not make the prohibition conditional, so the corrected
  wording a user writes after being flagged is not flagged again; a condition
  attached to the forbidden behaviour itself (`Do not keep trying until it
  works when the credentials are wrong.`) still is. The guard reads the
  negator's own clause: to its left a comma opens that clause only when it
  starts a coordinated one (`…, and do not retry until success`), so a
  parenthetical or a complement cannot hide an earlier negative
  (`It is not true, however, that you must never retry until it works.` is
  reported); an earlier negative counts with or without its apostrophe (`wont`
  as well as `won't`); and a condition introduced after the phrase
  (`…, if the queue is non-empty`) defeats the prohibition exactly as an
  unpunctuated one does, whether the condition is introduced by a comma, a
  dash, or a parenthesis (`Do not retry until it works (if the queue is
  non-empty).` is reported, as its comma form is). A parenthesis that opens
  anything other than an `if` / `when` / `whenever` condition is an aside or
  the author's own bound and leaves the prohibition whole
  (`Do not retry indefinitely (see the runbook).`,
  `Do not continue indefinitely (stop after ten items).`). Fronted and trailing
  conditions are treated consistently: both `If the queue is non-empty, do not
  retry until it works.` and `Do not retry until it works, if the queue is
  non-empty.` remain reportable because neither states an unconditional bound.
  Trailing conditions remain visible through ordinary modifiers (`Do not retry
  until it works, only if the queue is non-empty.`), so the prohibition is not
  mistaken for a bound.
  Finding descriptions and evidence text are unchanged, so existing baseline
  entries still match.
- H4's `Long system prompt with no context boundary markers` (MEDIUM) now also
  requires the prompt to demonstrate cross-context statefulness — carrying
  state, memory, or history across turns, tasks, or sessions — before it
  reports. A long, single-shot reference prompt that never asks the agent to
  carry anything between turns no longer reports this finding on length
  alone; the other H4 erosion patterns are unchanged. The statefulness signal
  is a recognizer, so a prompt that asks for carry-over in wording it does not
  list (`Keep the running tally from earlier questions in mind.`) is a known
  miss.
- H6's `System prompt references multiple output formats (…)` (MEDIUM) now
  requires each named format to carry its own output-format instruction, not
  a bare mention. A prompt that names two formats only while describing which
  file types a tool reads no longer reports this finding. An imperative taking
  the format as a direct object (`Always output JSON.`, `Return JSON only.`,
  `Emit XML.`) counts as an output instruction; a descriptive third-person
  clause (`The upstream service returns JSON.`) does not. That negative is
  correct only when the clause describes what some other system emits. A
  two-format *delivery of the agent's own reply* stated in the third person
  (`The agent's reply is delivered as JSON to the API and as Markdown to the
  UI.`) is recognized as the competing contract this rule exists to surface.
- H6's `System prompt has no explicit output format specification or example.`
  (LOW) no longer reports on a prompt that does specify one in an ordinary
  spelling. `Return Markdown only.` and `Return a plan as Markdown.` were both
  missed because the verb had to be immediately followed by `in`/`as`/`with`/
  `using`. The recognizer is deliberately not widened to arbitrary words before
  the format name, so `Output exactly one Markdown document.` is a known
  remaining miss — as is any wording that puts an unlisted word between the
  connector and the format name (`Reply using the YAML shape below.`) or uses
  an unlisted verb (`Produce a single JSON object.`). Each documented miss for
  the narrowed H4 and H6 rules now has a test that asserts the behaviour the
  rule should have and is expected to fail until the miss is fixed, so closing
  one of these gaps is a visible decision rather than a silent change.
- HERM recognizes explicit prose priority statements such as
  `Priority order is: … then …` without treating absence or uncertainty
  language as an ordering. A public-safe machine-readable case and scanner
  fixture preserve this boundary.

## [0.6.0] - 2026-09-12

### Added

- Opt-in baselines for incremental adoption: `scan --write-baseline FILE`
  records reviewed structural findings; `scan --baseline FILE` reports and
  gates remaining findings. Exact repository-relative identities and occurrence
  counts prevent file-wide or rule-wide suppression. Invalid inputs remain
  fatal, and baseline creation refuses to overwrite existing paths.
- Optional first-party GitHub Action `baseline` input for both terminal and
  SARIF output, with protection against a SARIF report overwriting the baseline.
  Reports disclose the acknowledged finding count; HERM scores are unchanged.
- The Claude Code hook now resolves LintLang without putting the edited
  project's directory on the import path. It prefers the installed `lintlang`
  executable, and uses `python3 -m lintlang` only with `-P` and
  `PYTHONSAFEPATH=1` on interpreters that support them. Previously the `-m`
  probe ran before the pinned version was compared, so a `lintlang.py` in an
  opened project could be executed by the hook.
- Root Claude Code marketplace manifest (`.claude-plugin/marketplace.json`)
  cataloging the existing `integrations/claude-code` plugin. Claude Code cannot
  install a plugin that no marketplace lists, so the adapter previously required
  a local checkout and `--plugin-dir`; `/plugin marketplace add
  hermes-labs-ai/lintlang` then `/plugin install lintlang@lintlang` now works
  from the repository. The marketplace is named `lintlang` rather than
  `hermes-labs`, which is already taken by the published
  `hermes-labs-ai/agent-signage` catalog.
- External MegaLinter plugin exposing the pinned LintLang scanner as
  `AI_LINTLANG`, with an exact configuration guide and clean/failing fixture
  coverage. Verified end to end in `oxsecurity/megalinter-python:v9.4.0`: the
  descriptor loads, `lintlang==0.5.3` installs at run time, a failing fixture
  exits 1, and a clean-only workspace exits 0.

### Fixed

- H2 recognizes explicit local verification bounds and negated retry
  prohibitions, reducing false positives for those instruction patterns.

## [0.5.3] - 2026-09-02

### Added

- Native Gemini CLI `AfterTool` extension that returns bounded LintLang repair
  context after successful `write_file` and `replace` edits.
- Native Claude Code `PostToolUse` plugin for successful `Write` and `Edit`
  operations, with shell-safe paths and an exact scanner-version contract.
- Native OpenCode 1.18.27 `tool.execute.after` adapter that scans explicit
  changed-file paths and skips ambiguous patch operations.

The Gemini extension passed a copied-install live host run and bundles the
repository source with a pinned runtime dependency. All three adapters are
non-blocking and never rewrite the changed file.

## [0.5.2] - 2026-09-02

### Added

- Native Hermes Agent `pre_verify` integration that scans changed
  instruction-bearing files once before a coding turn finishes. `PASS` and
  `REVIEW` remain non-blocking; `FAIL` or input `ERROR` reopens the turn with
  the exact local scan command.

## [0.5.1] - 2026-09-02

### Fixed

- Generated GitHub Code Scanning workflows now isolate SARIF upload permission
  in a second job, disable persisted checkout credentials, and preserve failed
  scan results through an artifact handoff.

## [0.5.0] - 2026-08-24

### Added

- `lintlang init --github` creates an idempotent, pinned GitHub Code Scanning
  workflow for an existing repository-owned instruction file. It auto-detects
  common agent-instruction paths, supports an explicit repository-relative
  `--path`, uploads native SARIF, and refuses silent overwrite unless `--force`
  is supplied.

## [0.4.1] - 2026-08-15

### Changed

- PyPI Homepage and Documentation links now point to the dedicated LintLang
  product page at https://hermes-labs.ai/lintlang. This is a metadata-only
  release; LintLang's scan behavior and GitHub Action interface are unchanged.

## [0.4.0] - 2026-08-13

### Added

- Deterministic SARIF 2.1.0 output for `lintlang scan --format sarif`, validated
  offline against the hash-frozen OASIS errata-01 schema. Findings use their
  most specific stable code as `ruleId`; severity maps to SARIF `level` without
  security metadata or custom fingerprints.
- Repository-relative, URI-encoded artifact locations. AST-extracted Python
  findings include evidence-supported line spans; structured YAML, JSON, and
  text findings remain file-level rather than inventing line or column data.
- An optional `sarif-file` input for the first-party composite Action and a
  least-privilege example that uploads the generated file with GitHub's
  immutable `upload-sarif` Action pin, even when verdict gating returns nonzero.

### Changed

- Release publication now checks out the GitHub Release tag, verifies that its
  `vX.Y.Z` value matches the package version and checked-out commit, runs Twine
  metadata checks, and uses immutable Action SHAs before trusted publishing.

### Fixed

- Quoted detector examples, inline code, fenced code, and metalinguistic
  descriptions no longer trigger H2, H4, or H5 merely by mentioning detector
  phrases. Live directives remain reportable, and scope-classification failures
  preserve prior reporting. This post-0.3.8 fix was merged separately in PR #41
  and remains regression-covered.

## [0.3.8] - 2026-08-05

### Added

- `H1.6`, a sub-code of H1 that reports tool pairs carrying no *differentia* —
  where every meaning-bearing term in one description also appears, or has a
  synonym, in the other. A description states what a tool is; a diagnosis states
  what distinguishes it from its nearest neighbour. An individually accurate
  description can still fail to distinguish its tool from a neighbouring tool.
  H1.6 reports that relational ambiguity before runtime. Schema validation
  cannot reach it because each colliding tool is individually valid.
- Detection uses a curated synonym lexicon, so it reaches some pairs that word
  overlap cannot. `Search the documentation` and `Search through the docs`
  score 0.25 on H1.5's Jaccard measure while carrying no distinguishing term
  under H1.6's model.
- Two shapes are distinguished. *Mutual* — neither tool distinguishes itself.
  *Domination* — one tool's every analysed term is covered by the other, so the
  finding identifies the less-specific description to repair.
- `Finding.sub_id` and `Finding.code`, so a finding can be cited precisely
  ("that's an H1.6") without renaming the pattern IDs already in use. JSON
  output gains a `code` field. `pattern_id` is unchanged.

### Changed

- Some pairs reported in 0.3.2 are now silent by design: a pair whose
  descriptions reference each other by name is treated as self-disambiguating
  and skipped, unless one of them declares itself an alias. Diffing findings
  across versions will show this.
- H1.6 findings are MEDIUM, not HIGH, so they inform a build rather than break
  one. `--fail-on fail` keys on CRITICAL/HIGH and is unaffected; use
  `--fail-on review` to gate on them. This is deliberate while the check's
  recall is unmeasured against a labelled corpus.
- H1.6 comparisons are scoped to tool definitions extracted from one parsed
  input. Directory scans do not aggregate definitions across files or infer
  that separate files share a selection namespace.

### Fixed

- Descriptions in non-Latin scripts are no longer reported as redundant.
  Tokenization matched ASCII only, so Chinese, Japanese, Korean, Cyrillic and
  Arabic descriptions produced no terms at all — and set containment holds
  vacuously for an empty set, so such a tool read as "dominated by" whatever it
  sat beside, with advice to delete it. Tokenization is now Unicode-aware, and a
  tool carrying too little analysable text is skipped rather than compared. The
  lexicon remains English, so synonyms in other languages are not detected.
- A tool whose description declares it an alias of another is now reported as a
  collision. Detection matches a fixed list of phrasings (`Compatibility alias
  for X`, `Deprecated. Use X`, `Superseded by X`); the same relationship phrased
  differently is still missed, the same way the synonym lexicon is finite.
- A tool named with an ordinary English word — `access`, `configure` — no
  longer suppresses findings against its neighbours merely because that word
  appears in their descriptions. Only an identifier-shaped name counts as one
  tool naming another.

Note for anyone diffing the source: several entries that appeared here during
development described defects introduced and fixed within this unreleased
branch, not behaviour any 0.3.2 user encountered. They have been removed. The
cardinality and name-suppression problems never shipped.

## [0.3.2] - 2026-08-04

### Added

- A first-party composite GitHub Action that installs LintLang from the selected
  action ref and preserves the CLI's verdict-based exit status.
- CI smoke coverage for successful and failing action invocations.
- A native pre-commit hook that visibly reviews explicit repository-owned
  instruction paths without blocking on heuristic verdicts by default.

### Changed

- The GitHub Actions quick start now uses `hermes-labs-ai/lintlang@v0.3.2`.
- The quick start now includes exercised `uvx` and isolated `pipx` paths.
- Repositories can opt into blocking pre-commit `FAIL` findings after reviewing
  their baseline.

## [0.3.1] - 2026-07-19

### Changed

- Python source scanning uses AST extraction for embedded prompts and the P1/P2 pipeline checks while preserving the offline, deterministic scan contract.
- An unsupported embedding experiment was removed from the candidate before release because an unavailable backend could not be distinguished from a clean result.

### Added

- **Provider-neutral preflight candidate:** deterministic analysis of one present
  instruction plus typed explicit context, with PF001-PF005 exact evidence,
  `ALLOW | NOTICE | HOLD | UNAVAILABLE | ERROR`, redacted-by-default JSON, and
  explicit source-bound correction previews. It never retrieves history or sends to a provider.
- **Version-of-record consistency gate** (`tests/test_version_consistency.py`): asserts `lintlang.__version__` equals `pyproject.toml`'s `[project].version`, reading source directly so it holds in a fresh clone. Fixes and guards against the prior drift where `__version__` reported `0.2.1` while the published artifact was `0.2.2`. This is the "separate gate" that `test_docs_consistency.py` names as out of its scope.
- **Fatal input-integrity channel:** missing, unreadable, or malformed requested inputs now produce explicit `ERROR` results in the CLI, `scan_file()`, and `scan_directory()`, and the CLI exits 1 regardless of `--fail-on`; another valid input can no longer mask omitted coverage.
- `compute_verdict(result)` and the public terminal/Markdown formatters preserve that `ERROR` state instead of treating an unread input with zero findings as clean; passing a findings list remains compatible after successful input.
- JSON output includes `input_error` for every path and uses `verdict: ERROR` for input failures instead of converting parse errors to INFO/PASS lint findings.
- README examples now report 0.3.1, and verdict/detector language is scoped to
  structural findings rather than runtime guarantees.
- Documentation consistency checks now forbid brittle suite-size claims and
  scope the bundled samples as regression fixtures rather than accuracy evidence.

### Notes

- Zero runtime dependency change — `pyyaml` remains the only runtime dependency.
- `0.3.0` was never published to PyPI or created as a GitHub Release. A public
  `v0.3.0` Git tag already points to an older, pre-fix commit, so this release
  advances to `0.3.1` rather than moving or reusing that immutable tag.

## [0.2.2] - 2026-04-26

### Added

- **`INTENT.md`** at repo root — Hermes Labs convention; one-page invariants doc covering accepts/refuses/non-goals + verification contract.
- **`evals/sample-detection-rate.sh`** — runnable regression check that scans the bundled samples and asserts the expected outcomes. This fixture is not an external accuracy evaluation.
- **`tests/test_docs_consistency.py`** — mechanical CI gate (three assertions) that fails the build if the README opener / latest CHANGELOG entry / `pytest --collect-only` count drift apart. Catches the fabrication-class pattern where a chisel pass updates one surface but leaves a stale figure on another. Replaces manual eyeball-grep audits with `pip install lintlang && pytest tests/test_docs_consistency.py`-checkable invariant.

### Changed

- **README refreshed for Hermes Labs Flagship Standard v1.** Added detector scope, a comparison with model-based review, explicit non-goals, and a reproduce-yourself line pointing at `evals/sample-detection-rate.sh`.

### Notes

- Chisel pass — README + structural docs only. No detector changes.
- Tier B coverage against `flagship-standard.md`: 6/7 (B6 plugin path is the acknowledged miss; queued for v0.3 when a formal `Protocol`/`register()` extension surface lands).
- Experimental E-series detector work was not shipped. Any future integration requires a public evidence corpus, hard-negative tests, and an explicit opt-in contract before it can affect existing CI results.

## [0.2.1] - 2026-04-13

### Added
- **H5 layered exemption system** — three-layer filtering reduces false positives on negatives:
  - Layer 1: Structural exemptions (HTML comments, code blocks, generated-file markers)
  - Layer 2: Phrase-level exemptions (privacy disclaimers, UI labels, descriptive text, idiomatic expressions)
  - Layer 3: Safety-context keyword window (existing behavior, now the fallback)
- **Expanded vague qualifier detection** — catches figurative verbs (`lean into`, `err on the side of`, `double down on`, `keep it simple`), broader ambiguous conditionals (`if appropriate`, `when possible`)
- **H6 code-aware format detection** — strips fenced code blocks, inline code, filenames, and CLI flags before counting format keywords (prevents `--json` flag from triggering mixed-format warnings)
- **Multi-file summary table** — box-drawing table with per-file verdict, findings breakdown, and scan timing (terminal output only, shown when >1 file scanned)
- **Vague qualifier deduplication** — identical matches within a file are reported once

### Changed
- Development status upgraded from Alpha to Production/Stable
- Author metadata updated.

## [0.2.0] - 2026-03-25

### Changed
- **Breaking: Replaced numeric HERM score with PASS/REVIEW/FAIL verdict** in terminal and markdown output
  - ❌ FAIL — any CRITICAL or HIGH finding
  - ⚠️ REVIEW — any MEDIUM finding
  - ✅ PASS — only LOW/INFO findings or none
- Terminal output now leads with verdict + severity summary instead of dimension bars
- Markdown report restructured around verdict + findings (no score in header)
- JSON output: verdict at top level, HERM score moved under `herm` key (preserved for programmatic use)
- `patterns` command simplified to show H1-H7 detectors only

### Added
- `--fail-on fail|review` CLI flag for verdict-based CI gating
- `compute_verdict()` function in public API
- `test_verdict.py` with 10 dedicated verdict logic tests
- `.md` extension support in `scan_directory` (SKILL.md files were silently skipped)
- Expanded `is_prompt_like` regex to recognize SKILL.md format (description/purpose/role patterns)

### Fixed
- SKILL.md files now get proper coverage instead of defaulting to 65% (low confidence)
- Scanning directories with .md instruction files now includes them automatically

### Deprecated
- `--fail-under` (HERM score threshold) still works but `--fail-on` is preferred

## [0.1.2] - 2026-03-02

### Changed
- Updated project URLs for PyPI backlinks (Homepage, Documentation, Repository, Bug Tracker, Changelog)

## [0.1.1] - 2026-03-02

### Fixed
- Standardized package metadata for Hermes Labs.
- Fixed publish workflow to use API token authentication
- Added community health files (CONTRIBUTING.md, SECURITY.md, CODE_OF_CONDUCT.md)
- Added dependabot configuration

## [0.1.0] — 2026-03-01

First public release.

### Core
- HERM v1.1 scoring engine (6 dimensions, 8 signal categories, coverage/confidence)
- H1-H7 structural detectors with Finding dataclass
- YAML, JSON, and plain text parsers with auto-detection
- Terminal (ANSI), Markdown, and JSON output formats
- `--fail-under` flag for CI gating

### CLI
- `lintlang scan` — scan files or directories
- `lintlang patterns` — list available patterns and dimensions
- `python -m lintlang` support via `__main__.py`
- `--format`, `--patterns`, `--min-severity`, `--no-suggestions` flags
- Dynamic pattern choices from registry

### Detectors
- **H1**: Empty/short/vague tool descriptions, duplicate names, word overlap (Jaccard + stopwords)
- **H2**: Missing constraint scaffolding, unbounded retry loops
- **H3**: Phantom required fields, missing param descriptions, generic names, nested object inspection
- **H4**: Context boundary erosion, missing scope signals
- **H5**: Negative instruction density, vague qualifiers
- **H6**: Mixed output formats, missing format specs, template variable detection
- **H7**: System message placement, consecutive roles, orphan tool results

### Programmatic API
- `scan_file()`, `scan_directory()`, `scan_config()`
- `ScanResult`, `HermResult`, `AgentConfig`, `Finding`, `Severity` exports
- PEP 561 `py.typed` marker
