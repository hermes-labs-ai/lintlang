"""H4.5 sees one Git listing per scan, even in a long-running process."""

import shutil
import subprocess
from pathlib import Path

import pytest

from lintlang import patterns
from lintlang.cli import main
from lintlang.integrations.hermes_agent import pre_verify
from lintlang.scanner import scan_directory, scan_file


@pytest.fixture
def repo(tmp_path, isolated_git):
    root = tmp_path.resolve()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    doc = Path(__file__).resolve().parents[1] / "samples/fixtures/tracked-references/instructions.md"
    shutil.copyfile(doc, root / "CLAUDE.md")
    source = root / "src/routes.ts"
    source.parent.mkdir()
    source.write_text("", encoding="utf-8")
    subprocess.run(["git", "add", "src/routes.ts"], cwd=root, check=True)
    source.unlink()  # Simulate a file omitted from a partial checkout.
    return root


def missing(repo):
    result = scan_file(repo / "CLAUDE.md")
    assert not result.input_error
    return [f.location for f in result.structural_findings if f.code == "H4.5"]


def test_index_only_change_is_visible_on_next_scan(repo):
    assert missing(repo) == []
    modified = (repo / "src").stat().st_mtime_ns
    subprocess.run(["git", "update-index", "--remove", "src/routes.ts"], cwd=repo, check=True)
    assert (repo / "src").stat().st_mtime_ns == modified
    assert missing(repo) == ["reference:src/routes.ts"]


def test_retry_after_git_is_unavailable(repo, monkeypatch):
    with monkeypatch.context() as patch:
        def unavailable(*args, **kwargs):
            raise OSError("git unavailable")

        patch.setattr(subprocess, "run", unavailable)
        assert missing(repo) == ["reference:src/routes.ts"]
    assert missing(repo) == []


@patterns._reference_batch()
def test_nested_indexed_references_restore_outer_snapshot_and_live_git(repo, monkeypatch):
    assert missing(repo) == []
    with monkeypatch.context() as patch, patterns.indexed_references(repo, frozenset()):
        patch.setattr(subprocess, "run", lambda *args, **kwargs: pytest.fail("unexpected Git lookup"))
        assert missing(repo) == ["reference:src/routes.ts"]
        with pytest.raises(RuntimeError), patterns.indexed_references(repo, frozenset({"src/routes.ts"})):
            assert missing(repo) == []
            raise RuntimeError
        assert missing(repo) == ["reference:src/routes.ts"]
    assert missing(repo) == []


def test_batch_failure_does_not_leak_into_another_scan(repo):
    with pytest.raises(RuntimeError), patterns._reference_batch():
        assert missing(repo) == []
        raise RuntimeError
    subprocess.run(["git", "update-index", "--remove", "src/routes.ts"], cwd=repo, check=True)
    assert missing(repo) == ["reference:src/routes.ts"]


@pytest.mark.parametrize("mode", ["directory", "cli", "hook"])
def test_multi_file_scans_share_only_their_own_listing(repo, monkeypatch, mode):
    docs = [str(repo / "AGENTS.md"), str(repo / "CLAUDE.md")]
    shutil.copyfile(docs[1], docs[0])
    run = subprocess.run
    listings = []

    def count(argv, *args, **kwargs):
        if "ls-files" in argv:
            listings.append(argv)
        return run(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", count)
    for expected in (1, 2):
        if mode == "directory":
            assert len(scan_directory(repo)) == 2
        elif mode == "cli":
            assert main(["scan", *docs]) == 0
        else:
            assert pre_verify(coding=True, attempt=0, changed_paths=docs) is None
        assert len(listings) == expected


def test_review_sink_task_cannot_reuse_an_expired_listing(repo):
    import asyncio

    subprocess.run(["git", "update-index", "--remove", "src/routes.ts"], cwd=repo, check=True)

    async def later():
        return missing(repo)

    async def run():
        tasks = []
        main(["scan", str(repo / "CLAUDE.md")], review_sink=lambda note: tasks.append(asyncio.create_task(later())))
        source = repo / "src/routes.ts"
        source.touch()
        subprocess.run(["git", "add", "src/routes.ts"], cwd=repo, check=True)
        source.unlink()
        assert await tasks[0] == []

    asyncio.run(run())


def test_copied_context_drops_expired_overrides_and_batches(repo):
    from contextvars import copy_context

    with patterns._reference_batch():
        assert missing(repo) == []
        batch = copy_context()
        with patterns.indexed_references(repo, frozenset()):
            outer = copy_context()
            with patterns.indexed_references(repo, frozenset({"src/routes.ts"})):
                nested = copy_context()
            assert nested.run(missing, repo) == ["reference:src/routes.ts"]
        assert outer.run(missing, repo) == []
    subprocess.run(["git", "update-index", "--remove", "src/routes.ts"], cwd=repo, check=True)
    assert batch.run(missing, repo) == ["reference:src/routes.ts"]


def test_synchronous_review_sink_starts_a_fresh_scan(repo):
    subprocess.run(["git", "update-index", "--remove", "src/routes.ts"], cwd=repo, check=True)
    observed = []

    def sink(note):
        source = repo / "src/routes.ts"
        source.touch()
        subprocess.run(["git", "add", "src/routes.ts"], cwd=repo, check=True)
        source.unlink()
        observed.append(missing(repo))

    main(["scan", str(repo / "CLAUDE.md")], review_sink=sink)
    assert observed == [[]]
