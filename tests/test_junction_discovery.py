"""Directory walks must not descend through Windows junctions."""
import os
import stat
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from lintlang.instructions import discover_instruction_files
from lintlang.scanner import _walk_symlink, scan_directory


@pytest.mark.parametrize("tag, skip", [(0xA0000003, True), (0, False), (0x9000001A, False)])
def test_mount_points_are_pruned_without_pruning_all_reparse_points(monkeypatch, tag, skip):
    monkeypatch.setattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003, raising=False)
    metadata = SimpleNamespace(st_mode=stat.S_IFDIR, st_reparse_tag=tag)
    monkeypatch.setattr(Path, "lstat", lambda path: metadata)
    assert _walk_symlink(Path("subdirectory"), None) is skip


@pytest.mark.skipif(os.name != "nt", reason="requires a native Windows directory junction")
def test_native_walk_prunes_child_junction_but_honors_named_root(tmp_path):
    root = tmp_path / "repository"
    other = tmp_path / "other fixture"
    root.mkdir()
    other.mkdir()
    kept = root / "AGENTS.md"
    kept.write_text("# Agent\nOnly answer questions about the project.\n", encoding="utf-8")
    (other / "CLAUDE.md").write_text("# Other agent\nAnswer questions.\n", encoding="utf-8")
    link = root / "linked"
    subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", "linked", r"..\other fixture"],
                   cwd=root, check=True, capture_output=True)
    try:
        assert (link / "CLAUDE.md").is_file()
        assert discover_instruction_files(root) == [kept]
        assert list(scan_directory(root)) == [str(kept)]
        assert discover_instruction_files(link) == [link / "CLAUDE.md"]
        assert list(scan_directory(link)) == [str(link / "CLAUDE.md")]
        assert discover_instruction_files(other) == [other / "CLAUDE.md"]
    finally:
        link.rmdir()
