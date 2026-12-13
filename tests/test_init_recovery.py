"""Initialization conflicts and failure recovery in synthetic repositories."""

import os

import pytest

from lintlang import github_init
from lintlang.cli import main


def make_link(link, target, **options):
    try:
        link.symlink_to(target, **options)
    except OSError as error:
        if getattr(error, "winerror", None) == 1314:
            pytest.skip("Windows symlink privilege unavailable")
        raise


@pytest.fixture
def repository(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    (tmp_path / "AGENTS.md").write_text("# Instructions\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_dangling_workflow_link_is_a_clean_error(repository, capsys):
    workflows = repository / ".github/workflows"
    workflows.mkdir(parents=True)
    link = workflows / "lintlang.yml"
    make_link(link, "missing.yml")
    assert main(["init", "--github"]) == 1
    assert link.is_symlink()
    assert not (workflows / "missing.yml").exists()
    assert "symlink" in capsys.readouterr().err


@pytest.mark.parametrize("component", [".github", ".github/workflows", ".github/workflows/lintlang.yml"])
def test_symlink_destinations_never_write_outside_repository(repository, tmp_path_factory, component):
    outside = tmp_path_factory.mktemp("init-outside")
    sentinel = outside / "sentinel"
    sentinel.write_text("preserve", encoding="utf-8")
    link = repository / component
    link.parent.mkdir(parents=True, exist_ok=True)
    if component.endswith(".yml"):
        make_link(link, sentinel)
    else:
        make_link(link, outside, target_is_directory=True)
    assert main(["init", "--github", "--force"]) == 1
    assert sentinel.read_text(encoding="utf-8") == "preserve"
    assert sorted(item.name for item in outside.iterdir()) == ["sentinel"]


def test_failed_forced_replacement_preserves_previous_file_and_retry(repository, monkeypatch):
    assert main(["init", "--github"]) == 0
    workflow = repository / ".github/workflows/lintlang.yml"
    workflow.write_text("old workflow\n", encoding="utf-8")
    workflow.chmod(0o640)
    expected_mode = workflow.stat().st_mode & 0o777
    real_replace = os.replace

    def fail_replace(*args):
        raise OSError("synthetic failure")

    with monkeypatch.context() as patcher:
        patcher.setattr(github_init.os, "replace", fail_replace)
        assert main(["init", "--github", "--force"]) == 1
    assert workflow.read_text(encoding="utf-8") == "old workflow\n"
    assert list(workflow.parent.glob(".lintlang-*")) == []
    assert os.replace is real_replace
    assert main(["init", "--github", "--force"]) == 0
    assert "hermes-labs-ai/lintlang@" in workflow.read_text(encoding="utf-8")
    assert workflow.stat().st_mode & 0o777 == expected_mode
    assert main(["init", "--github"]) == 0


def test_invalid_workflow_encoding_and_conflicting_parent_fail_cleanly(repository, capsys):
    workflows = repository / ".github/workflows"
    workflows.mkdir(parents=True)
    workflow = workflows / "lintlang.yml"
    workflow.write_bytes(b"\xff")
    assert main(["init", "--github", "--force"]) == 1
    assert workflow.read_bytes() == b"\xff"
    assert "could not read or write" in capsys.readouterr().err


def test_non_directory_workflow_parent_is_clean_error(repository, capsys):
    parent = repository / ".github"
    parent.write_text("not a directory", encoding="utf-8")
    assert main(["init", "--github"]) == 1
    assert parent.read_text(encoding="utf-8") == "not a directory"
    assert "could not read or write" in capsys.readouterr().err


@pytest.mark.parametrize("flags", [[], ["--advisory"]])
def test_forced_update_refuses_read_only_workflow(repository, flags):
    args = ["init", "--github", *flags]
    assert main(args) == 0
    workflow, = (repository / ".github/workflows").glob("*.yml")
    workflow.write_bytes(b"manual edits")
    workflow.chmod(0o444)
    try:
        assert main([*args, "--force"]) == 1
        assert workflow.read_bytes() == b"manual edits"
    finally:
        workflow.chmod(0o600)


@pytest.mark.parametrize("force", [False, True])
def test_competing_creator_wins(repository, monkeypatch, force):
    workflow = repository / ".github/workflows/lintlang.yml"
    workflow.parent.mkdir(parents=True)
    real_mkdir = type(workflow).mkdir

    def competing_create(path, *args, **kwargs):
        real_mkdir(path, *args, **kwargs)
        if path == workflow.parent:
            workflow.write_bytes(b"competing workflow")

    monkeypatch.setattr(type(workflow), "mkdir", competing_create)
    assert main(["init", "--github", *(["--force"] if force else [])]) == 1
    assert workflow.read_bytes() == b"competing workflow"


def test_write_failure_never_publishes_partial_workflow(repository, monkeypatch):
    workflow = repository / ".github/workflows/lintlang.yml"

    def fail_sync(fd):
        raise OSError("synthetic sync failure")

    with monkeypatch.context() as patcher:
        patcher.setattr(os, "fsync", fail_sync)
        assert main(["init", "--github"]) == 1
    assert not workflow.exists()
    assert not list(workflow.parent.glob(".lintlang-*"))
    assert main(["init", "--github"]) == 0


@pytest.mark.skipif(os.name != "nt", reason="native Windows junction")
def test_windows_junction_never_writes_outside_repository(repository, tmp_path_factory):
    import subprocess

    outside = tmp_path_factory.mktemp("init-junction")
    link = repository / ".github"
    subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", ".github", str(outside)],
                   cwd=repository, check=True, capture_output=True)
    try:
        assert main(["init", "--github", "--force"]) == 1
        assert not list(outside.iterdir())
    finally:
        link.rmdir()


@pytest.mark.skipif(os.name == "nt", reason="byte filenames require POSIX")
def test_unencodable_target_leaves_no_empty_workflow(repository):
    name = os.fsdecode(b"bad-\xff.md")
    try:
        (repository / name).write_bytes(b"# Instructions")
    except OSError as error:
        pytest.skip(f"filesystem does not permit non-UTF-8 filenames: {error}")
    assert main(["init", "--github", "--path", name]) == 1
    assert not (repository / ".github/workflows/lintlang.yml").exists()
    assert main(["init", "--github"]) == 0


def test_change_during_staging_is_not_overwritten(repository, monkeypatch):
    assert main(["init", "--github"]) == 0
    workflow = repository / ".github/workflows/lintlang.yml"
    workflow.write_bytes(b"version one")

    def write_again(fd):
        workflow.write_bytes(b"version two")

    monkeypatch.setattr(os, "fsync", write_again)
    assert main(["init", "--github", "--force"]) == 1
    assert workflow.read_bytes() == b"version two"
    assert not list(workflow.parent.glob(".lintlang-*"))


@pytest.mark.skipif(os.name == "nt", reason="POSIX umask")
@pytest.mark.parametrize("mask", [0o022, 0o077, 0o027])
@pytest.mark.parametrize("links", [True, False])
def test_creation_respects_umask_with_or_without_hard_links(repository, monkeypatch, mask, links):
    import errno

    def unsupported(*args):
        raise OSError(errno.ENOTSUP, "synthetic unsupported link")

    if not links:
        monkeypatch.setattr(os, "link", unsupported)
    old = os.umask(mask)
    try:
        assert main(["init", "--github"]) == 0
    finally:
        os.umask(old)
    workflow = repository / ".github/workflows/lintlang.yml"
    assert workflow.stat().st_mode & 0o777 == 0o666 & ~mask
    assert main(["init", "--github"]) == 0


@pytest.mark.skipif(os.name == "nt", reason="POSIX exclusive-create fallback")
def test_failed_fallback_does_not_remove_a_newer_file(repository, monkeypatch):
    import errno

    workflow = repository / ".github/workflows/lintlang.yml"
    fallback = False

    def unsupported(*args):
        nonlocal fallback
        fallback = True
        raise OSError(errno.EPERM, "synthetic unsupported link")

    def interrupt(fd):
        if fallback:
            workflow.unlink()
            workflow.write_bytes(b"another writer")
            raise OSError("synthetic I/O failure")

    monkeypatch.setattr(os, "link", unsupported)
    monkeypatch.setattr(os, "fsync", interrupt)
    assert main(["init", "--github"]) == 1
    assert workflow.read_bytes() == b"another writer"


@pytest.mark.parametrize("fallback", [False, pytest.param(True, marks=pytest.mark.skipif(
    os.name == "nt", reason="POSIX fallback",
))])
def test_interrupted_creation_can_be_retried(repository, monkeypatch, fallback):
    import errno

    publishing = False

    def unsupported(*args):
        nonlocal publishing
        publishing = True
        raise OSError(errno.ENOTSUP, "synthetic unsupported link")

    def interrupt(fd):
        if publishing or not fallback:
            raise KeyboardInterrupt

    with monkeypatch.context() as patcher:
        patcher.setattr(os, "link", unsupported)
        patcher.setattr(os, "fsync", interrupt)
        with pytest.raises(KeyboardInterrupt):
            main(["init", "--github"])
    assert not list((repository / ".github/workflows").iterdir())
    assert main(["init", "--github"]) == 0
