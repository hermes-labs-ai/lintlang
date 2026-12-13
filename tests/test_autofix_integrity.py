"""Failure and recovery checks for the single-file automatic rewrite."""

import errno
import os
import stat
import sys
from pathlib import Path

import pytest

from lintlang.autofix import AutoFixError, prepare_fix, write_fix

ORIGINAL = "# Instructions\r\n\r\nDon’t be verbose.\r\nKeep 🌍.\n".encode()


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "AGENTS.md"
    path.write_bytes(ORIGINAL)
    return path


@pytest.mark.skipif(os.name == "nt", reason="POSIX access modes")
@pytest.mark.parametrize("mask", [0, 0o022, 0o077])
def test_backup_cannot_expose_private_input(source, mask):
    source.chmod(0o600)
    prepared = prepare_fix(source, backup=True)
    old = os.umask(mask)
    try:
        write_fix(prepared, backup=True)
    finally:
        os.umask(old)
    assert stat.S_IMODE(prepared.backup_path.stat().st_mode) == 0o600
    assert prepared.backup_path.read_bytes() == ORIGINAL
    assert stat.S_IMODE(source.stat().st_mode) == 0o600
    assert source.read_bytes() == ORIGINAL.replace("Don’t be verbose".encode(), b"Be concise")


@pytest.mark.parametrize("backup", [True, False])
def test_read_only_input_can_be_previewed_but_not_replaced(source, backup):
    source.chmod(stat.S_IREAD)
    try:
        prepared = prepare_fix(source, backup=backup)
        assert prepared.rewrite_count == 1
        with pytest.raises(AutoFixError, match="not writable"):
            write_fix(prepared, backup=backup)
        assert source.read_bytes() == ORIGINAL
        assert list(source.parent.iterdir()) == [source]
    finally:
        source.chmod(stat.S_IREAD | stat.S_IWRITE)


def test_backup_is_complete_before_it_becomes_visible(source, monkeypatch):
    prepared = prepare_fix(source, backup=True)

    def interrupt(fd):
        assert not prepared.backup_path.exists()
        raise OSError("interrupted sync")

    monkeypatch.setattr(os, "fsync", interrupt)
    with pytest.raises(AutoFixError, match="interrupted sync"):
        write_fix(prepared, backup=True)
    assert source.read_bytes() == ORIGINAL
    assert list(source.parent.iterdir()) == [source]


def test_backup_created_after_preview_is_never_replaced(source):
    prepared = prepare_fix(source, backup=True)
    prepared.backup_path.write_bytes(b"other backup")
    with pytest.raises(AutoFixError, match="backup"):
        write_fix(prepared, backup=True)
    assert source.read_bytes() == ORIGINAL
    assert prepared.backup_path.read_bytes() == b"other backup"
    assert sorted(source.parent.iterdir()) == [source, prepared.backup_path]


@pytest.mark.parametrize("change", ["remove", "overwrite", "replace", "source"])
def test_concurrent_change_after_backup_stops_rewrite(source, monkeypatch, change):
    prepared = prepare_fix(source, backup=True)
    backup = prepared.backup_path
    sync = os.fsync

    def change_after_backup(fd):
        sync(fd)
        if backup.exists():
            if change == "remove":
                backup.unlink()
            elif change == "overwrite":
                backup.write_bytes(b"later backup")
            elif change == "replace":
                replacement = source.with_suffix(".new")
                replacement.write_bytes(ORIGINAL)
                os.replace(replacement, backup)
            else:
                source.write_bytes(b"later edit")

    monkeypatch.setattr(os, "fsync", change_after_backup)
    with pytest.raises(AutoFixError):
        write_fix(prepared, backup=True)
    assert source.read_bytes() == (b"later edit" if change == "source" else ORIGINAL)
    if change == "remove":
        assert not backup.exists()
    else:
        assert backup.read_bytes() == (b"later backup" if change == "overwrite" else ORIGINAL)
    assert not list(source.parent.glob(".*.lintlang-*"))


def test_replacement_failure_keeps_source_and_recoverable_backup(source, monkeypatch):
    prepared = prepare_fix(source, backup=True)

    def interrupt(src: Path, dest: Path):
        assert dest == source and Path(src).read_bytes() == prepared.updated
        raise OSError("interrupted replacement")

    monkeypatch.setattr(os, "replace", interrupt)
    with pytest.raises(AutoFixError, match="interrupted replacement"):
        write_fix(prepared, backup=True)
    assert source.read_bytes() == prepared.backup_path.read_bytes() == ORIGINAL
    assert sorted(source.parent.iterdir()) == [source, prepared.backup_path]


def test_unavailable_backup_publication_leaves_no_partial_writes(source, monkeypatch):
    prepared = prepare_fix(source, backup=True)

    def unsupported(src, dest):
        assert Path(src).read_bytes() == ORIGINAL
        assert dest == prepared.backup_path
        raise OSError("publication unavailable")

    monkeypatch.setattr(os, "rename" if os.name == "nt" else "link", unsupported)
    with pytest.raises(AutoFixError, match="publication unavailable"):
        write_fix(prepared, backup=True)
    assert source.read_bytes() == ORIGINAL
    assert list(source.parent.iterdir()) == [source]


def test_successful_replace_does_not_unlink_reused_temporary_name(source, monkeypatch):
    prepared = prepare_fix(source)
    replace = os.replace
    reused = []

    def reuse_name(src, dest):
        replace(src, dest)
        Path(src).write_bytes(b"other writer")
        reused.append(Path(src))

    monkeypatch.setattr(os, "replace", reuse_name)
    write_fix(prepared)
    assert source.read_bytes() == prepared.updated
    assert reused[0].read_bytes() == b"other writer"


@pytest.mark.skipif(sys.platform not in {"linux", "darwin"}, reason="exclusive rename platforms")
@pytest.mark.parametrize("code", [errno.EPERM, errno.ENOTSUP])
def test_linkless_backup_publishes_private_complete_file(source, monkeypatch, code):
    prepared = prepare_fix(source, backup=True)

    def unsupported(src, dest):
        assert not dest.exists()
        assert Path(src).read_bytes() == ORIGINAL
        raise OSError(code, os.strerror(code))

    monkeypatch.setattr(os, "link", unsupported)
    write_fix(prepared, backup=True)
    assert prepared.backup_path.read_bytes() == ORIGINAL
    assert stat.S_IMODE(prepared.backup_path.stat().st_mode) == 0o600
    assert source.read_bytes() == prepared.updated
    assert sorted(source.parent.iterdir()) == [source, prepared.backup_path]


@pytest.mark.skipif(os.name == "nt", reason="POSIX link fallback")
def test_linkless_backup_never_replaces_racing_writer(source, monkeypatch):
    prepared = prepare_fix(source, backup=True)

    def competing_writer(src, dest):
        dest.write_bytes(b"competing writer")
        raise OSError(errno.ENOTSUP, "links unsupported")

    monkeypatch.setattr(os, "link", competing_writer)
    with pytest.raises(AutoFixError, match="Cannot create backup"):
        write_fix(prepared, backup=True)
    assert source.read_bytes() == ORIGINAL
    assert prepared.backup_path.read_bytes() == b"competing writer"
    assert sorted(source.parent.iterdir()) == [source, prepared.backup_path]


@pytest.mark.skipif(os.name == "nt", reason="POSIX link fallback")
def test_no_exclusive_publication_method_refuses_rewrite(source, monkeypatch):
    prepared = prepare_fix(source, backup=True)

    def unavailable(src, dest):
        raise OSError(errno.ENOTSUP, "unsupported")

    monkeypatch.setattr(os, "link", unavailable)
    monkeypatch.setattr("lintlang.autofix._rename_exclusive", unavailable)
    with pytest.raises(AutoFixError, match="Cannot create backup"):
        write_fix(prepared, backup=True)
    assert source.read_bytes() == ORIGINAL
    assert list(source.parent.iterdir()) == [source]


@pytest.mark.skipif(os.name == "nt", reason="POSIX access modes")
def test_backup_refuses_nonprivate_mode_before_writing(source, monkeypatch):
    prepared = prepare_fix(source, backup=True)
    fstat = os.fstat

    def shared_mode(fd):
        result = fstat(fd)
        assert result.st_size == 0
        return os.stat_result((result.st_mode | 0o044, *result[1:]))

    monkeypatch.setattr(os, "fstat", shared_mode)
    with pytest.raises(AutoFixError, match="private backup"):
        write_fix(prepared, backup=True)
    assert source.read_bytes() == ORIGINAL
    assert list(source.parent.iterdir()) == [source]


@pytest.mark.skipif(os.name == "nt", reason="POSIX link fallback")
def test_no_link_fallback_for_unrelated_io_errors(source, monkeypatch):
    prepared = prepare_fix(source, backup=True)

    def io_error(src, dest):
        raise OSError(errno.EIO, "disk error")

    monkeypatch.setattr(os, "link", io_error)
    with pytest.raises(AutoFixError, match="disk error"):
        write_fix(prepared, backup=True)
    assert source.read_bytes() == ORIGINAL
    assert list(source.parent.iterdir()) == [source]


@pytest.mark.skipif(os.name == "nt", reason="POSIX backup allocation")
def test_backup_identity_after_first_allocation(source, monkeypatch):
    prepared = prepare_fix(source, backup=True)
    fstat = os.fstat

    def allocation_dependent_id(fd):
        result = fstat(fd)
        if not result.st_size:
            return os.stat_result((result.st_mode, 0, *result[2:]))
        return result

    monkeypatch.setattr(os, "fstat", allocation_dependent_id)
    write_fix(prepared, backup=True)
    assert prepared.backup_path.read_bytes() == ORIGINAL
    assert source.read_bytes() == prepared.updated
    assert sorted(source.parent.iterdir()) == [source, prepared.backup_path]
