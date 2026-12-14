"""Keep the published retry example runnable without optional dependencies."""

import io
import runpy
import sys
import tarfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "examples/real-world/retry-bounds/replay.py"


def test_retry_controls(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", [str(SCRIPT)])
    runpy.run_path(str(SCRIPT), run_name="__main__")
    out = capsys.readouterr().out
    assert out.count("H2 at ") == 2
    assert "hazard-unbounded-retry/SKILL.md:12" in out
    assert "hazard-unbounded-loop/SKILL.md:12" in out
    assert "12 controls checked" in out


def test_changed_snapshot_is_rejected(tmp_path):
    archive = tmp_path / "snapshot.tar.gz"
    entry = tarfile.TarInfo("source-abcdef/skills/tool/SKILL.md")
    data = b"Changed skill"
    entry.size = len(data)
    with tarfile.open(archive, "w:gz") as output:
        output.addfile(entry, io.BytesIO(data))
    replay = runpy.run_path(str(SCRIPT))
    with pytest.raises(ValueError, match="do not match"):
        replay["skill_files"](archive, "abcdef", 1, "0" * 64)
