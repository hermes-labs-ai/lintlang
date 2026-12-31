"""H4.5 path resolution: every directory from the document up to the repository root, never above it."""

from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

import pytest

from lintlang import patterns
from lintlang.parsers import parse_file
from lintlang.scanner import scan_file


def write(path: Path, text: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def h45(doc: Path) -> list[str]:
    result = scan_file(doc)
    assert result.input_error is None
    assert result.skipped is None
    return [f.location for f in result.structural_findings if f.code == "H4.5"]


@pytest.mark.parametrize("resource", ["scripts/collect.py", "references/guide.md", "assets/schema.json"])
def test_skill_resource_table_link_detects_a_removed_directory(tmp_path, resource):
    doc = write(
        tmp_path / "catalog" / "archive-helper" / "SKILL.md",
        "---\nname: archive-helper\ndescription: Helps review the archive.\n---\n"
        "\n## Reference files\n\n| File | Purpose |\n| --- | --- |\n"
        f"| [{resource}]({resource}) | Helper for creating an archive entry. |\n"
        "| `scripts/mentioned.py` | A prose reference. |\n"
        "| Example: [future script](scripts/future.py) | Provided by the reader. |\n"
        "| Example | [Future asset](assets/future.json) |\n"
        "| Stray link fragment ](scripts/fragment.py) |\n"
        "| [Other directory](fixtures/related.py) |\n"
        "| [Nested resource](scripts/helpers/prepare.py) |\n"
        "| [Format](assets/lookup.json) | Optional; use only when present. |\n"
        "| [Report](assets/report.json) | Generated on your machine after each run. |\n"
        "| [Collector](scripts/collector.py) \\| optional local helper | CLI tool for creating entries. |\n"
        "\n```md\n[Link syntax sample](scripts/syntax.py)\n```\n",
    )
    assert h45(doc) == [f"reference:{resource}"]
    write(doc.parent / resource)
    assert f"reference:{resource}" not in h45(doc)


def nested_repo(root: Path, body: str) -> Path:
    """`repo/pkg/.claude/CLAUDE.md` naming paths relative to `pkg/`; `repo/src/` exists but is empty."""
    (root / ".git").mkdir(parents=True)
    (root / "src").mkdir()
    write(root / "pkg" / "src" / "index.ts")
    return write(root / "pkg" / ".claude" / "CLAUDE.md", body)


def test_only_paths_missing_from_every_ancestor_are_reported(tmp_path):
    doc = nested_repo(tmp_path.resolve(), "Entry point is `src/index.ts`.\nRouting is in `src/gone.ts`.\n")
    assert h45(doc) == ["reference:src/gone.ts"]


def test_anchoring_stays_beside_the_document_or_at_the_repository_root(tmp_path):
    # `pkg/lib/` exists, but only `.claude/` and the repository root anchor a path.
    root = tmp_path.resolve()
    doc = nested_repo(root, "Utilities are in `lib/missing.ts`.\n")
    (root / "pkg" / "lib").mkdir()
    assert h45(doc) == []


def test_resolution_never_reads_above_the_repository_root(tmp_path, monkeypatch):
    parent = tmp_path.resolve()
    repo = parent / "repo"
    write(parent / "src" / "outside.ts")  # exists only above the repository root
    doc = nested_repo(repo, "Entry point is `src/index.ts`.\nShared code is in `src/outside.ts`.\n")

    probed: list[Path] = []
    for name in ("exists", "is_dir", "is_file", "stat"):
        original = getattr(Path, name)

        def spy(self, *args, _original=original, **kwargs):
            probed.append(Path(self))
            return _original(self, *args, **kwargs)

        monkeypatch.setattr(Path, name, spy)

    assert h45(doc) == ["reference:src/outside.ts"]
    assert repo / "src" / "outside.ts" in probed
    outside = [p for p in probed if p.is_relative_to(parent) and not p.is_relative_to(repo)]
    assert outside == []


def test_accepted_risk_a_path_at_an_intermediate_ancestor_hides_a_missing_local_one(tmp_path):
    # `a/b/AGENTS.md` means `a/b/src/x.ts`, but `a/src/x.ts` exists: no finding, as with
    # repository-root resolution.
    root = tmp_path.resolve()
    (root / ".git").mkdir()
    (root / "a" / "b" / "src").mkdir(parents=True)
    write(root / "a" / "src" / "x.ts")
    doc = write(root / "a" / "b" / "AGENTS.md", "Main module is `src/x.ts`.\n")
    assert h45(doc) == []


def test_without_a_repository_only_the_document_directory_is_used(tmp_path, monkeypatch):
    # No `.git` anywhere: resolution and anchoring stay beside the document, as before.
    monkeypatch.setattr(patterns, "_repository_root", lambda start: None)
    root = tmp_path.resolve()
    write(root / "src" / "other.py")
    write(root / "docs" / "src" / "app.py")
    doc = write(root / "docs" / "AGENTS.md", "See `src/app.py`, `src/gone.py` and `src/other.py`.\n")
    assert h45(doc) == ["reference:src/gone.py", "reference:src/other.py"]


def placeholder_repo(root: Path, body: str) -> Path:
    (root / ".git").mkdir()
    (root / "src" / "lib" / "db").mkdir(parents=True)
    return write(root / "AGENTS.md", body)


@pytest.mark.parametrize("token", ["src/lib/db/yourModule.ts", "src/YourComponent.tsx"])
def test_camel_case_your_placeholder_is_not_reported(tmp_path, token):
    doc = placeholder_repo(tmp_path.resolve(), f"Put the code in `{token}`.\n")
    assert h45(doc) == []


@pytest.mark.parametrize("token", [
    "src/yourself.ts", "src/yours.ts", "src/barChart.tsx", "src/nameFormatter.ts", "src/sampleRate.ts",
    "src/MySQLClient.ts",
])
def test_real_file_names_near_the_placeholder_filter_are_still_reported(tmp_path, token):
    # Beside the evidenced placeholder, so only the narrow camelCase `your` check is exercised.
    doc = placeholder_repo(tmp_path.resolve(), f"The adapter is `src/lib/db/yourModule.ts`.\nSee `{token}`.\n")
    assert h45(doc) == [f"reference:{token}"]


def escape_repo(root: Path) -> Path:
    """`root/repo` with `src/`; `root/outside/present.txt` exists above it."""
    repo = root / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "src").mkdir()
    write(root / "outside" / "present.txt")
    return repo


def test_dot_dot_reference_does_not_report_on_files_outside_the_repository(tmp_path):
    # Reporting the absent file and not the present one would disclose what exists
    # outside the repository, e.g. on a CI runner, in the scan output.
    repo = escape_repo(tmp_path.resolve())
    doc = write(repo / "AGENTS.md", "Read `src/../../outside/present.txt`.\nRead `src/../../outside/absent.txt`.\n")
    assert h45(doc) == []


def test_dot_dot_reference_that_stays_inside_the_repository_is_still_reported(tmp_path):
    # Only a path whose resolved location leaves the repository is suppressed;
    # `docs/../src/...` never leaves it, so a missing target is still a finding.
    repo = escape_repo(tmp_path.resolve())
    (repo / "docs").mkdir()
    write(repo / "src" / "real.ts")
    doc = write(repo / "AGENTS.md", "Read `docs/../src/missing.ts`.\\nRead `docs/../src/real.ts`.\\n")
    assert h45(doc) == ["reference:docs/../src/missing.ts"]


def test_symlink_out_of_the_repository_does_not_report_on_files_outside_it(tmp_path):
    repo = escape_repo(tmp_path.resolve())
    (repo / "src" / "ext").symlink_to(tmp_path.resolve() / "outside", target_is_directory=True)
    doc = write(repo / "AGENTS.md", "Read `src/ext/present.txt`.\nRead `src/ext/absent.txt`.\n")
    assert h45(doc) == []


def test_symlink_inside_the_repository_still_resolves(tmp_path):
    repo = escape_repo(tmp_path.resolve())
    write(repo / "lib" / "real.ts")
    (repo / "src" / "alias").symlink_to(repo / "lib", target_is_directory=True)
    doc = write(repo / "AGENTS.md", "See `src/alias/real.ts`.\nSee `src/alias/gone.ts`.\n")
    assert h45(doc) == ["reference:src/alias/gone.ts"]


def test_a_very_long_reference_is_not_resolved_component_by_component(tmp_path):
    # A 40 KB backticked token of 20,000 segments took minutes when every
    # candidate was resolved for containment before its existence was checked.
    repo = escape_repo(tmp_path.resolve())
    doc = write(repo / "AGENTS.md", "See `src/" + "a/" * 20000 + "x.ts`.\n")
    started = time.monotonic()
    h45(doc)
    assert time.monotonic() - started < 10


def test_a_reference_through_a_symlink_loop_does_not_crash_the_scan(tmp_path):
    repo = escape_repo(tmp_path.resolve())
    (repo / "src" / "loop").symlink_to(repo / "src" / "loop", target_is_directory=True)
    doc = write(repo / "AGENTS.md", "See `src/loop/x.ts`.\n")
    # Path.exists() returns False on a loop, and Path.resolve() may suppress
    # it. The scan must still skip the unresolvable reference.
    result = scan_file(doc)
    assert result.input_error is None
    assert [f for f in result.structural_findings if f.code == "H4.5"] == []


def test_strict_resolution_failure_does_not_report_a_reference(tmp_path, monkeypatch):
    repo = escape_repo(tmp_path.resolve())
    doc = write(repo / "AGENTS.md", "See `src/loop/x.ts`.\n")
    original_resolve = Path.resolve

    def resolve(self, *args, **kwargs):
        if self.name == "x.ts" and kwargs.get("strict"):
            raise OSError("unresolvable symbolic link")
        return original_resolve(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", resolve)
    assert h45(doc) == []


# ---------------------------------------------------------------------------
# Resolution context: the named classes from the October 2026 hand-labelled
# corpus. Each reference below is one the disk-only test reports; the class
# resolves it, and the genuine-missing controls beside them keep reporting.
# ---------------------------------------------------------------------------


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def test_tracked_file_missing_from_a_partial_checkout_is_not_reported(tmp_path, isolated_git):
    # The October labels were made against full tracked trees. A sparse
    # checkout that never materialised a tracked file must not report it,
    # while a path in neither tree still reports - as non-existent, because
    # the tracked tree was there to check.
    repo = tmp_path.resolve() / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    write(repo / "src" / "kept.ts")
    _git(repo, "add", "src/kept.ts")
    (repo / "src" / "kept.ts").unlink()
    (repo / "src").rmdir()
    doc = write(repo / "AGENTS.md", "Entry point is `src/kept.ts`.\nMissing is `src/ghost.ts`.\n")
    findings = [f for f in scan_file(doc).structural_findings if f.code == "H4.5"]
    assert [f.location for f in findings] == ["reference:src/ghost.ts"]
    assert "does not exist" in findings[0].description


def test_wording_without_a_tracked_tree_does_not_claim_non_existence(tmp_path):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "src").mkdir()
    doc = write(repo / "AGENTS.md", "Missing is `src/ghost.ts`.\n")
    findings = [f for f in scan_file(doc).structural_findings if f.code == "H4.5"]
    assert len(findings) == 1
    assert "is not present in this checkout" in findings[0].description
    assert "does not exist" not in findings[0].description


def test_subproject_base_the_document_names(tmp_path):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "src").mkdir()
    write(repo / "pkg" / "sub" / "src" / "util.ts")
    doc = write(
        repo / "AGENTS.md",
        "Before writing traversal logic, check `pkg/sub/src/` for reusable code.\n"
        "The collector lives in `src/util.ts`. The scanner lives in `src/ghost.ts`.\n",
    )
    assert h45(doc) == ["reference:src/ghost.ts"]


def test_cross_skill_reference_via_a_named_skill_file(tmp_path):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    write(repo / "skills" / "skill-b" / "sections" / "list.md")
    (repo / "skills" / "skill-a" / "sections").mkdir(parents=True)
    doc = write(
        repo / "skills" / "skill-a" / "SKILL.md",
        "The full reference is in the skill-b skill (`skill-b/SKILL.md`, `sections/list.md`).\n",
    )
    assert h45(doc) == []


def test_cross_skill_reference_via_a_possessive(tmp_path):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    write(repo / "skills" / "beta" / "sections" / "scope.md")
    (repo / "skills" / "alpha" / "sections").mkdir(parents=True)
    doc = write(
        repo / "skills" / "alpha" / "SKILL.md",
        "2. Then Read Beta's `sections/scope.md` in full; pick surfaces.\n",
    )
    assert h45(doc) == []


def test_cross_skill_reference_via_a_wrapped_attribution(tmp_path):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    write(repo / "skills" / "other-skill" / "references" / "map.md")
    (repo / "skills" / "this-skill" / "references").mkdir(parents=True)
    doc = write(
        repo / "skills" / "this-skill" / "SKILL.md",
        "Conventions established in `other-skill`'s\n`references/map.md` apply here.\n",
    )
    assert h45(doc) == []


def test_write_target_governed_across_a_wrapped_line(tmp_path):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "out").mkdir()
    doc = write(
        repo / "AGENTS.md",
        "4. Write the user's original phrase, exactly as they said it, into\n"
        "   `out/words.txt` under the project root with your file-write tool.\n",
    )
    assert h45(doc) == []


def test_write_target_direct_object(tmp_path):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "records").mkdir()
    doc = write(repo / "AGENTS.md", "You MUST maintain `records/log.md` using the following format:\n")
    assert h45(doc) == []


def test_write_target_contents_follow_in_a_fence(tmp_path):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / ".github" / "workflows").mkdir(parents=True)
    doc = write(
        repo / "AGENTS.md",
        "Create the workflow manually:\n\n`.github/workflows/ci.yml`:\n\n```yaml\nname: ci\n```\n",
    )
    assert h45(doc) == []


def test_illustrative_hedge_after_the_path(tmp_path):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "docs").mkdir()
    doc = write(repo / "AGENTS.md", "| Adoption evidence | `docs/report.md` or similar |\n")
    assert h45(doc) == []


def test_illustrative_alternative_locations(tmp_path):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / ".github").mkdir()
    doc = write(
        repo / "AGENTS.md",
        "The config lives at `lsp.json` at the repo root or at `.github/lsp.json` in the repo.\n",
    )
    assert h45(doc) == []


def test_illustrative_path_fetched_from_a_parameterised_repository(tmp_path):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / ".github").mkdir()
    doc = write(
        repo / "AGENTS.md",
        "### Funding\n\nUse `get_file_contents` to fetch `.github/FUNDING.yml` from `{owner}/{repo}`.\n",
    )
    assert h45(doc) == []


def test_example_marker_before_a_comma(tmp_path):
    # "(e.g., `path`)": the marker's final full stop is followed by a comma,
    # which defeated the line filter's trailing word boundary.
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / ".github" / "workflows").mkdir(parents=True)
    doc = write(
        repo / "AGENTS.md",
        "- **File:** The workflow file path (e.g., `.github/workflows/review.yml`)\n",
    )
    assert h45(doc) == []


def test_genuine_reference_still_reports_beside_class_shaped_decoys(tmp_path):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "src").mkdir()
    write(repo / "pkg" / "sub" / "src" / "util.ts")
    doc = write(
        repo / "AGENTS.md",
        "Before writing traversal logic, check `pkg/sub/src/` for reusable code.\n"
        "The collector lives in `src/util.ts`.\n"
        "Routes are defined in `src/routes.ts`.\n",
    )
    assert h45(doc) == ["reference:src/routes.ts"]


def test_samples_h45_context_fixture(tmp_path, isolated_git):
    # Supply a repository even when running from a source archive.
    _git(tmp_path, "init", "-q")
    (tmp_path / "src").mkdir()
    fixture = shutil.copytree(Path(__file__).parents[1] / "samples/h45-context", tmp_path / "sample")
    _git(tmp_path, "add", "sample")
    # Beta exists only in the index, as it would in a sparse checkout.
    (fixture / "fixtures/skills/beta").rename(tmp_path / "unrelated")
    assert h45(fixture / "AGENTS.md") == ["reference:src/ghost.ts"]
    assert h45(fixture / "fixtures/skills/main/SKILL.md") == []


@pytest.mark.parametrize(
    ("sentence", "missing"),
    [
        # Destinations can be created. Inputs and attachments must exist.
        ("Save the quarterly summary to the team channel, then attach `src/missing.ts` for reference.", "src/missing.ts"),
        ("Record `src/ghost.ts` in the manifest before the migration runs.", "src/ghost.ts"),
        ("Save the summary into `src/summary.md` from the raw data in `src/raw-data.json` at the end.", "src/raw-data.json"),
        ("Save the summary from the raw data in `src/raw-data.json` at the end.", "src/raw-data.json"),
        ("Save the extract from the database into `src/extract.json` before the run.", None),
        ("Save the output in `src/output.md` before the run.", None),
        ("Save the report to `src/report.md` and a copy to `src/copy.md` before the run.", None),
        ("Save the report to `src/report.md` and the appendix to `src/appendix.md`.", None),
        ("Save the summary into `src/summary.md` and the details into `src/details.md`.", None),
        ("Save the report to `src/report.md` and the notes in `src/notes.md`.", None),
        ("Save the log to `src/run.log` and the report to `src/report.md`.", None),
        ("Save the data into `src/a.json` and the summary in `src/b.md`.", None),
        ("Record the events in `src/events.log` and the summary in `src/summary.md`.", None),
        ("Save the data into `src/a.json`, the summary in `src/b.md`.", None),
        ("Save the data into `src/a.json`, the summary in `src/b.md`, and the index in `src/c.md`.", None),
        ("Save the file from `src/template.md` in `src/dest.md`.", "src/template.md"),
        ("Save the summary into `src/summary.md`, from the raw data in `src/raw-data.json`.", "src/raw-data.json"),
        ("Save the report to `src/report.md` and the extract from the archive to `src/extract.json`.", None),
        ("Save the report to `src/report.md` and the extract from the archive into `src/extract.json`.", None),
        ("Save the summary into `src/summary.md` from the raw data and the index to `src/index.md`.", None),
        ("Save the summary into `src/summary.md` from the raw data, the index to `src/index.md`.", None),
        ("Save the log to `src/run.log` (exported from the console) and the report to `src/report.md`.", None),
        ("Save the report to `src/report.md` and the extract from `src/archive.json` to `src/extract.json`.", "src/archive.json"),
        ("Save the report to `src/report.md` and the extract from `src/archive.json` into `src/extract.json`.", "src/archive.json"),
        ("Save the report to `src/report.md` and the extract from `src/archive.json` in `src/extract.json`.", "src/archive.json"),
        ("Save the log to `src/run.log` (exported from the console) and the report in `src/report.md`.", None),
        ("Save the log to `src/run.log` and the extract from the archive (exported from the console) in `src/extract.json`.", "src/extract.json"),
        ("Save the log to `src/run.log` and the extract from the (exported from the console) archive in `src/extract.json`.", "src/extract.json"),
    ],
)
def test_write_targets_exempt_destinations_only(tmp_path, sentence, missing):
    (tmp_path / ".git").mkdir()
    (tmp_path / "src").mkdir()
    doc = write(tmp_path / "AGENTS.md", sentence + "\n")
    assert h45(doc) == ([] if missing is None else [f"reference:{missing}"])


def test_write_target_unrelated_shell_fence_is_not_the_files_contents(tmp_path):
    # F1/P3: a referenced data file followed by a shell block - the block
    # holds commands, not the file's contents. (The yaml-fence control is
    # test_write_target_contents_follow_in_a_fence.)
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "config").mkdir()
    doc = write(
        repo / "AGENTS.md",
        "The parser reads its grammar from `config/grammar.yml`:\n\n```bash\n./scripts/rebuild.sh\n```\n",
    )
    assert h45(doc) == ["reference:config/grammar.yml"]


def test_cross_skill_bare_word_without_attribution_still_reports(tmp_path):
    # F2/P5: `test` is a harness name in this sentence, not an attribution;
    # that a sibling directory shares the word does not resolve the path.
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    write(repo / "skills" / "test" / "sections" / "fixtures.md")
    (repo / "skills" / "alpha" / "sections").mkdir(parents=True)
    doc = write(
        repo / "skills" / "alpha" / "SKILL.md",
        "Run the `test` harness first, then follow `sections/fixtures.md` step by step.\n",
    )
    assert h45(doc) == ["reference:sections/fixtures.md"]


def test_illustrative_fetch_does_not_cover_a_vendored_copy_with_the_same_basename(tmp_path):
    # F3/P4: the section fetches docs/remote-guide.md from a parameterised
    # remote; the vendored local copy is a different path the fetch branch
    # never named, and it is genuinely missing.
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "docs").mkdir()
    (repo / "vendor").mkdir()
    doc = write(
        repo / "AGENTS.md",
        "### Mirroring reference files\n\n"
        "Use `get_file_contents` to fetch `docs/remote-guide.md` from `{owner}/{repo}` at runtime.\n\n"
        "Our vendored copy lives at `vendor/remote-guide.md` and loads at startup.\n",
    )
    assert h45(doc) == ["reference:vendor/remote-guide.md"]


def test_illustrative_alternative_locations_must_be_homes_for_the_same_file(tmp_path):
    # F3/P12: same basename and an "or", but two distinct files in two
    # distinct directories, both required - neither is a home of the other.
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "env" / "prod").mkdir(parents=True)
    (repo / "env" / "staging").mkdir(parents=True)
    doc = write(
        repo / "AGENTS.md",
        "Load `env/prod/settings.json` or `env/staging/settings.json`; "
        "both files are required, one per environment.\n",
    )
    assert h45(doc) == ["reference:env/prod/settings.json", "reference:env/staging/settings.json"]


def test_subproject_base_does_not_resolve_an_unrelated_reference_from_a_grandparent(tmp_path):
    # F4/P11: the document names tools/ci/docker/ for image work; ci/run.sh
    # shares no tail with the named directory, so the grandparent base
    # `tools` must not resolve it.
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "tools" / "ci" / "docker").mkdir(parents=True)
    write(repo / "tools" / "ci" / "run.sh")
    (repo / "ci").mkdir()
    doc = write(
        repo / "AGENTS.md",
        "Work inside `tools/ci/docker/` when changing the image build.\n"
        "The pipeline entry point is `ci/run.sh`.\n",
    )
    assert h45(doc) == ["reference:ci/run.sh"]


@pytest.fixture
def case_sensitive_tmp_path(tmp_path: Path) -> Path:
    probe = tmp_path / "CASE_SENSITIVITY_PROBE"
    probe.touch()
    case_insensitive = probe.with_name(probe.name.lower()).exists()
    probe.unlink()
    if case_insensitive:
        pytest.skip("requires a case-sensitive filesystem")
    return tmp_path


@pytest.mark.parametrize(
    "second_line",
    [
        "- The uppercase `.github/PULL_REQUEST_TEMPLATE.md` is a legacy copy kept for GitHub compatibility.",
        "- GitHub renders `.github/PULL_REQUEST_TEMPLATE.md` from a separate sync; do not edit it directly.",
        "- `.github/PULL_REQUEST_TEMPLATE.md` is a separate file owned by the docs team.",
    ],
)
def test_distinct_file_roles_require_both_spellings(case_sensitive_tmp_path, second_line):
    repo = case_sensitive_tmp_path.resolve()
    (repo / ".git").mkdir()
    write(repo / ".github" / "PULL_REQUEST_TEMPLATE.md")
    first_line = "- Always edit `.github/pull_request_template.md` when a new check is added."
    doc = write(repo / "AGENTS.md", f"{first_line}\n{second_line}\n")
    assert h45(doc) == ["reference:.github/pull_request_template.md"]


@pytest.mark.parametrize(
    "instructions",
    [
        "- Check `.github/pull_request_template.md`\n- Check `.github/PULL_REQUEST_TEMPLATE.md`\n",
        "- Check `.github/pull_request_template.md` or `.github/PULL_REQUEST_TEMPLATE.md` before drafting the description.\n",
        "- First check `.github/pull_request_template.md`\n- Then check `.github/PULL_REQUEST_TEMPLATE.md`\n",
        "1. Check `.github/pull_request_template.md`\n2. Then check `.github/PULL_REQUEST_TEMPLATE.md`\n",
        "- Check `.github/pull_request_template.md`\n- Next, check `.github/PULL_REQUEST_TEMPLATE.md`\n",
        "- Also check `.github/pull_request_template.md`\n- Instead check `.github/PULL_REQUEST_TEMPLATE.md`\n",
    ],
)
def test_alternative_spellings_accept_one_existing_file(tmp_path, instructions):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    write(repo / ".github" / "pull_request_template.md")
    assert h45(write(repo / "AGENTS.md", instructions)) == []


# --- December 2026: facts from the read of 73 public skill collections ---


@pytest.mark.parametrize(
    "sentence",
    [
        "If `docs/brand.md` exists, read it before asking questions.",
        "- **Context:** if `docs/brand.md` exists, read it first.",
        "If `docs/brand.md` or `docs/design.md` exists, read whichever is there.",
        "If `docs/brand.md` exists (or `docs/old.md`, in older setups), read it.",
        "If `docs/brand.md` (or `docs/old.md`) exists, read it.",
        "Check whether `docs/brand.md` is present, then continue.",
        "If `./docs/brand.md` exists, read it.",
        "If `docs/brand.md#voice` exists, read it.",
    ],
)
def test_a_path_whose_existence_is_the_condition_is_not_reported(tmp_path, sentence):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "docs").mkdir()
    assert h45(write(repo / "AGENTS.md", sentence + "\n")) == []


@pytest.mark.parametrize(
    "sentence",
    [
        "If tests fail, read `docs/brand.md`.",
        "If tests fail, read `docs/brand.md`. A summary exists.",
        "If builds fail, `docs/brand.md` explains which runner exists.",
        "Read `docs/brand.md` if deadlines exist.",
        "When reviewing, follow `docs/brand.md`, which is available to everyone.",
        "If `docs/brand.md` disagrees with the code, call `exists()` on the path.",
        "The `when` field in `docs/brand.md` is available to every rule.",
        "Prefer `if` over ternaries: `docs/brand.md` exists to explain why.",
    ],
)
def test_a_condition_about_something_else_still_reports(tmp_path, sentence):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "docs").mkdir()
    assert h45(write(repo / "AGENTS.md", sentence + "\n")) == ["reference:docs/brand.md"]


@pytest.mark.parametrize(
    "body",
    [
        "See [`docs/cli.md`](https://github.com/acme/tool/blob/main/docs/cli.md) first.\n",
        "See [the `docs/cli.md` page](https://acme.dev/cli) first.\n",
        "See [`docs/cli.md`][cli] first.\n\n[cli]: https://acme.dev/cli\n",
        "See [`docs/cli.md`][] first.\n\n[`docs/cli.md`]: https://acme.dev/cli\n",
    ],
)
def test_the_text_of_a_full_link_is_not_a_local_path(tmp_path, body):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "docs").mkdir()
    assert h45(write(repo / "AGENTS.md", body)) == []


@pytest.mark.parametrize(
    "body",
    [
        "See [`docs/cli.md`](docs/cli.md) first.\n",
        "See `docs/cli.md` and [the site](https://acme.dev/cli).\n",
        "See [`docs/cli.md`][cli] first.\n\n[cli]: docs/cli.md\n",
        "See [`docs/cli.md`][cli] first.\n\n[other]: https://acme.dev/cli\n",
        "See [`docs/cli.md`][cli] first.\n\n```md\n[cli]: https://acme.dev/cli\n```\n",
    ],
)
def test_a_link_that_does_not_lead_to_a_full_url_still_reports(tmp_path, body):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "docs").mkdir()
    assert h45(write(repo / "AGENTS.md", body)) == ["reference:docs/cli.md"]


@pytest.mark.parametrize(
    ("piece", "count"), [("[a](https://" + "x" * 32, 250), ("[a](https://", 250), ("if" + " " * 128, 60), ("if ", 2_500), ("if `a` ", 1_250)]
)
def test_long_lines_grow_in_step(tmp_path, piece, count):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "docs").mkdir()

    def seconds(times: int) -> float:
        filler = piece * times
        config = parse_file(write(repo / "AGENTS.md", f"{filler} `docs/one.md` {filler} `docs/two.md`\n"))
        best = float("inf")
        for _ in range(3):
            started = time.process_time()
            patterns._detect_dangling_references(config)
            best = min(best, time.process_time() - started)
        return best

    # Four times the text: about 4 when linear, about 16 when quadratic.
    assert seconds(4 * count) < 9 * seconds(count) + 0.05
