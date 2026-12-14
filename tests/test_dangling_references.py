"""H4.5 path resolution: every directory from the document up to the repository root, never above it."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

import pytest

from lintlang import patterns
from lintlang.scanner import scan_file


def write(path: Path, text: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def h45(doc: Path) -> list[str]:
    return [f.location for f in scan_file(doc).structural_findings if f.code == "H4.5"]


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


def test_path_relative_to_an_intermediate_ancestor_is_found(tmp_path):
    doc = nested_repo(tmp_path.resolve(), "Entry point is `src/index.ts`.\n")
    assert h45(doc) == []


def test_path_missing_from_every_ancestor_is_still_reported(tmp_path):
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


def test_tracked_file_missing_from_a_partial_checkout_is_not_reported(tmp_path):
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


def test_variant_branch_two_casings_one_exists(tmp_path):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    write(repo / ".github" / "pull_request_template.md")
    doc = write(
        repo / "AGENTS.md",
        "- Check `.github/pull_request_template.md`\n- Check `.github/PULL_REQUEST_TEMPLATE.md`\n",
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


def test_samples_h45_context_fixture():
    fixture = Path(__file__).parent.parent / "samples" / "h45-context"
    assert h45(fixture / "AGENTS.md") == ["reference:src/ghost.ts"]
    assert h45(fixture / "fixtures" / "skills" / "main" / "SKILL.md") == []


# ---------------------------------------------------------------------------
# Review narrowing (WP1-REVIEW F1-F5): each class stops at its own stated
# definition. The references below wear a class's clothing but are genuinely
# dangling, so they keep reporting; the class-shaped controls above keep
# resolving.
# ---------------------------------------------------------------------------


def test_write_target_preposition_governing_another_object_still_reports(tmp_path):
    # F1/P1: "to" governs "the team channel"; the path is an attachment (a
    # read) in the next clause, not the write target.
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "src").mkdir()
    doc = write(
        repo / "AGENTS.md",
        "Save the quarterly summary to the team channel, then attach `src/missing.ts` for reference.\n",
    )
    assert h45(doc) == ["reference:src/missing.ts"]


def test_write_target_path_recorded_into_another_file_still_reports(tmp_path):
    # F1/P2: the manifest is what gets written; the path is the input being
    # recorded into it, so the sentence names a different destination.
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "src").mkdir()
    doc = write(
        repo / "AGENTS.md",
        "Record `src/ghost.ts` in the manifest before the migration runs.\n",
    )
    assert h45(doc) == ["reference:src/ghost.ts"]


def test_write_target_source_after_a_governed_destination_still_reports(tmp_path):
    # The verb's destination is `src/summary.md`; `src/raw-data.json` is
    # the source the summary is made from ("from the raw data in ..."),
    # not a second write target. The last-preposition reach must not
    # claim it through the already-governed destination.
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "src").mkdir()
    doc = write(
        repo / "AGENTS.md",
        "Save the summary into `src/summary.md` from the raw data in `src/raw-data.json` at the end.\n",
    )
    assert h45(doc) == ["reference:src/raw-data.json"]


def test_write_target_source_container_without_an_earlier_destination_still_reports(tmp_path):
    # "from the raw data in `path`": the locative phrase makes the path
    # the container the source lives in, not the verb's output.
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "src").mkdir()
    doc = write(
        repo / "AGENTS.md",
        "Save the summary from the raw data in `src/raw-data.json` at the end.\n",
    )
    assert h45(doc) == ["reference:src/raw-data.json"]


def test_write_target_directional_preposition_after_a_source_phrase_still_excused(tmp_path):
    # Control: a directional preposition after a "from ..." phrase still
    # names the destination the verb writes to.
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "src").mkdir()
    doc = write(
        repo / "AGENTS.md",
        "Save the extract from the database into `src/extract.json` before the run.\n",
    )
    assert h45(doc) == []


def test_write_target_locative_without_a_source_phrase_still_excused(tmp_path):
    # Control: "save the output in `path`" — the locative governs the
    # path directly when no source phrase intervenes.
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "src").mkdir()
    doc = write(
        repo / "AGENTS.md",
        "Save the output in `src/output.md` before the run.\n",
    )
    assert h45(doc) == []


@pytest.mark.parametrize(
    "sentence",
    [
        # The maintainer's round-2 probes: the second path is a
        # coordinated second destination of the same verb.
        "Save the report to `src/report.md` and a copy to `src/copy.md` before the run.",
        "Save the report to `src/report.md` and the appendix to `src/appendix.md`.",
        "Save the summary into `src/summary.md` and the details into `src/details.md`.",
        "Save the report to `src/report.md` and the notes in `src/notes.md`.",
        # The red team's round-2 reproductions, including asyndetic
        # and three-destination coordination.
        "Save the log to `src/run.log` and the report to `src/report.md`.",
        "Save the data into `src/a.json` and the summary in `src/b.md`.",
        "Record the events in `src/events.log` and the summary in `src/summary.md`.",
        "Save the data into `src/a.json`, the summary in `src/b.md`.",
        "Save the data into `src/a.json`, the summary in `src/b.md`, and the index in `src/c.md`.",
    ],
)
def test_write_target_coordinated_destinations_still_excused(tmp_path, sentence):
    # A creation verb governs every conjunct of a compound destination:
    # an earlier governed object with no intervening source phrase does
    # not spend the verb's governance.
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "src").mkdir()
    doc = write(repo / "AGENTS.md", sentence + "\n")
    assert h45(doc) == []


def test_write_target_destination_after_a_saturated_source_still_excused(tmp_path):
    # The "from ..." phrase is already closed by its own backticked
    # object (`src/template.md`, which still reports as a dangling
    # source); the locative after it names the verb's destination.
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "src").mkdir()
    doc = write(
        repo / "AGENTS.md",
        "Save the file from `src/template.md` in `src/dest.md`.\n",
    )
    assert h45(doc) == ["reference:src/template.md"]


def test_write_target_source_after_a_comma_still_reports(tmp_path):
    # Control: a comma joins the source phrase to the spent
    # destination; the source path still reports. (Reading the comma
    # as coordination would excuse it.)
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "src").mkdir()
    doc = write(
        repo / "AGENTS.md",
        "Save the summary into `src/summary.md`, from the raw data in `src/raw-data.json`.\n",
    )
    assert h45(doc) == ["reference:src/raw-data.json"]


@pytest.mark.parametrize(
    "sentence",
    [
        # Round-3 reproductions: a "from ..." phrase belonging to the
        # judged conjunct itself, to a completed earlier adjunct, or
        # to a parenthetical intervenes before a coordinated
        # destination. The judged preposition is directional, so the
        # path is a destination of the verb, not part of the source.
        "Save the report to `src/report.md` and the extract from the archive to `src/extract.json`.",
        "Save the report to `src/report.md` and the extract from the archive into `src/extract.json`.",
        "Save the summary into `src/summary.md` from the raw data and the index to `src/index.md`.",
        "Save the summary into `src/summary.md` from the raw data, the index to `src/index.md`.",
        "Save the log to `src/run.log` (exported from the console) and the report to `src/report.md`.",
    ],
)
def test_write_target_directional_destination_after_an_intervening_source_still_excused(tmp_path, sentence):
    # Only a locative phrase can sit inside a source phrase ("from
    # the raw data in `path`"); a directional phrase after any
    # "from ..." names a further destination of the verb, so an
    # intervening source marker does not spend its governance.
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "src").mkdir()
    doc = write(repo / "AGENTS.md", sentence + "\n")
    assert h45(doc) == []


@pytest.mark.parametrize(
    "sentence",
    [
        # The from-phrase is closed by its own backticked object
        # before the destination's preposition: the source still
        # reports, the directional destination is excused.
        "Save the report to `src/report.md` and the extract from `src/archive.json` to `src/extract.json`.",
        "Save the report to `src/report.md` and the extract from `src/archive.json` into `src/extract.json`.",
    ],
)
def test_write_target_source_closed_by_its_object_still_reports(tmp_path, sentence):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "src").mkdir()
    doc = write(repo / "AGENTS.md", sentence + "\n")
    assert h45(doc) == ["reference:src/archive.json"]


def test_write_target_locative_destination_after_a_saturated_intervening_source_still_excused(tmp_path):
    # Round 4: the intervening "from ..." phrase is already closed by
    # its own backticked object (`src/archive.json`, which still
    # reports as a dangling source) before the judged locative, so it
    # cannot contain the judged path; the locative names the second
    # conjunct's destination, not the source's container.
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "src").mkdir()
    doc = write(
        repo / "AGENTS.md",
        "Save the report to `src/report.md` and the extract from `src/archive.json` in `src/extract.json`.\n",
    )
    assert h45(doc) == ["reference:src/archive.json"]


def test_write_target_locative_destination_after_a_parenthetical_source_still_excused(tmp_path):
    # Round 4: the only "from ..." sits inside a parenthetical on the
    # first conjunct that closes before the judged locative; it
    # claims nothing about the second conjunct, whose locative names
    # the verb's destination.
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "src").mkdir()
    doc = write(
        repo / "AGENTS.md",
        "Save the log to `src/run.log` (exported from the console) and the report in `src/report.md`.\n",
    )
    assert h45(doc) == []


def test_write_target_locative_in_a_source_phrase_holding_a_parenthetical_aside_still_reports(tmp_path):
    # Round 5 (G1): the parenthetical aside sits inside the governing
    # source phrase itself ("from the archive (exported from the
    # console)"), not on another conjunct. The aside's nested "from"
    # is part of the governing phrase, so the phrase is still open at
    # the judged locative and the path is the source's container: it
    # reports, exactly as the same phrase does without the earlier
    # governed destination. (Round 4's nearest-marker selection
    # qualified the aside's marker instead and excused the path.)
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "src").mkdir()
    doc = write(
        repo / "AGENTS.md",
        "Save the log to `src/run.log` and the extract from the archive (exported from the console) in `src/extract.json`.\n",
    )
    assert h45(doc) == ["reference:src/extract.json"]


def test_write_target_locative_in_a_source_phrase_opening_with_a_parenthetical_aside_still_reports(tmp_path):
    # Round 5 (G1w): the aside precedes the governing phrase's object
    # noun ("from the (exported from the console) archive"); the
    # governing marker still opens the phrase that contains the
    # judged locative, so the path reports.
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    (repo / "src").mkdir()
    doc = write(
        repo / "AGENTS.md",
        "Save the log to `src/run.log` and the extract from the (exported from the console) archive in `src/extract.json`.\n",
    )
    assert h45(doc) == ["reference:src/extract.json"]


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


def test_variant_branch_casings_the_prose_distinguishes_still_report(case_sensitive_tmp_path):
    # F5/P6: the document itself assigns the two casings different roles
    # (the one to edit vs the legacy uppercase copy), so they are not
    # interchangeable host spellings of one file.
    repo = case_sensitive_tmp_path.resolve()
    (repo / ".git").mkdir()
    write(repo / ".github" / "PULL_REQUEST_TEMPLATE.md")
    doc = write(
        repo / "AGENTS.md",
        "- Always edit `.github/pull_request_template.md` when a new check is added.\n"
        "- The uppercase `.github/PULL_REQUEST_TEMPLATE.md` is a legacy copy kept for GitHub compatibility.\n",
    )
    assert h45(doc) == ["reference:.github/pull_request_template.md"]


def test_variant_branch_rendered_counterpart_still_report(case_sensitive_tmp_path):
    # F5/V9: the distinction is functional, not lexical - the uppercase
    # file is a rendered artifact the reader must not edit, so no casing
    # vocabulary appears. Co-listing alone is not equivalence: with the
    # default inverted, a mention line that predicates anything about
    # one spelling's file defeats the variant class.
    repo = case_sensitive_tmp_path.resolve()
    (repo / ".git").mkdir()
    write(repo / ".github" / "PULL_REQUEST_TEMPLATE.md")
    doc = write(
        repo / "AGENTS.md",
        "- Always edit `.github/pull_request_template.md` when a new check is added.\n"
        "- GitHub renders `.github/PULL_REQUEST_TEMPLATE.md` from a separate sync; do not edit it directly.\n",
    )
    assert h45(doc) == ["reference:.github/pull_request_template.md"]


def test_variant_branch_separate_file_other_owner_still_report(case_sensitive_tmp_path):
    # F5/V10: the uppercase file is a separate file with its own owner.
    # As in V9, nothing names a casing; the mention line predicates the
    # file (separateness, ownership), which is a distinction, not an
    # offer of an alternative spelling.
    repo = case_sensitive_tmp_path.resolve()
    (repo / ".git").mkdir()
    write(repo / ".github" / "PULL_REQUEST_TEMPLATE.md")
    doc = write(
        repo / "AGENTS.md",
        "- Always edit `.github/pull_request_template.md` when a new check is added.\n"
        "- `.github/PULL_REQUEST_TEMPLATE.md` is a separate file owned by the docs team.\n",
    )
    assert h45(doc) == ["reference:.github/pull_request_template.md"]


def test_variant_branch_or_joined_spellings_stay_variants(tmp_path):
    # Pin for the inverted default's affirmative signal: the two
    # spellings joined by "or" on one line are offered as alternatives
    # for the same lookup, so the missing one stays excused. (Passes on
    # the pre-inversion build too - it pins the signal, not the fix.)
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    write(repo / ".github" / "pull_request_template.md")
    doc = write(
        repo / "AGENTS.md",
        "- Check `.github/pull_request_template.md` or `.github/PULL_REQUEST_TEMPLATE.md` before drafting the description.\n",
    )
    assert h45(doc) == []


# ---------------------------------------------------------------------------
# F5 round 3 (WP1-REVIEW re-check): the bare-offer grammar imposes no
# word order - a sequencing word before the offer verb is the same
# offer as one after it. Each test below fails on fc7c470, where the
# sequencing word was only accepted after the verb, so the missing
# casing reported.
# ---------------------------------------------------------------------------


def test_variant_branch_sequencing_word_before_the_verb_stays_variants(tmp_path):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    write(repo / ".github" / "pull_request_template.md")
    doc = write(
        repo / "AGENTS.md",
        "- First check `.github/pull_request_template.md`\n"
        "- Then check `.github/PULL_REQUEST_TEMPLATE.md`\n",
    )
    assert h45(doc) == []


def test_variant_branch_numbered_sequencing_before_the_verb_stays_variants(tmp_path):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    write(repo / ".github" / "pull_request_template.md")
    doc = write(
        repo / "AGENTS.md",
        "1. Check `.github/pull_request_template.md`\n"
        "2. Then check `.github/PULL_REQUEST_TEMPLATE.md`\n",
    )
    assert h45(doc) == []


def test_variant_branch_sequencing_word_with_comma_stays_variants(tmp_path):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    write(repo / ".github" / "pull_request_template.md")
    doc = write(
        repo / "AGENTS.md",
        "- Check `.github/pull_request_template.md`\n"
        "- Next, check `.github/PULL_REQUEST_TEMPLATE.md`\n",
    )
    assert h45(doc) == []


def test_variant_branch_also_and_instead_before_the_verb_stay_variants(tmp_path):
    repo = tmp_path.resolve()
    (repo / ".git").mkdir()
    write(repo / ".github" / "pull_request_template.md")
    doc = write(
        repo / "AGENTS.md",
        "- Also check `.github/pull_request_template.md`\n"
        "- Instead check `.github/PULL_REQUEST_TEMPLATE.md`\n",
    )
    assert h45(doc) == []
