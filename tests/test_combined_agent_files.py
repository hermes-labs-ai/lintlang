"""Where the shared list of agent files meets the missing-path check and O1."""

from __future__ import annotations

from pathlib import Path

import pytest

from lintlang.cli import main


def write(root: Path, name: str, text: str = "x\n") -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture(autouse=True)
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").mkdir()
    write(tmp_path, "AGENTS.md", "# Rules\n\nRun `make test` before you push.\n")
    return tmp_path


def test_documentation_named_by_its_full_path_is_not_called_unscanned(repo, capsys):
    write(repo, "docs/README.md", "You are an agent. Run make.\n")
    assert main(["scan", ".", str(repo / "docs/README.md")]) == 0
    assert "Not scanned" not in capsys.readouterr().out
