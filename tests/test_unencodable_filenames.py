"""A surrogate-escaped path must never become a successful Unicode identity."""

import io
import json
import os
from pathlib import Path

import pytest

from lintlang.cli import main
from lintlang.scanner import scan_source

BAD = "private-\udcff.py"
GOOD = "valid-有🌍.py"
SOURCE = "CONFIDENCE_THRESHOLD = 0.75\n"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path(".git").mkdir()
    Path(GOOD).write_text(SOURCE, encoding="utf-8")
    monkeypatch.setattr("sys.stdin", io.StringIO(SOURCE))


@pytest.mark.parametrize("fmt", ["terminal", "markdown", "json", "sarif", "gitlab"])
def test_unencodable_virtual_path_preserves_sibling_and_blocks_baseline(repo, capsys, fmt):
    status = main(["scan", GOOD, "-", "--stdin-filename", BAD, "--format", fmt,
                   "--write-baseline", "inventory.json"])
    out, err = capsys.readouterr()
    assert status == 1
    assert not Path("inventory.json").exists()
    assert "UTF-8" in err
    (out + err).encode("utf-8", "strict")
    if fmt in ("sarif", "gitlab"):
        assert "private-" not in out + err
        doc = json.loads(out)
        if fmt == "sarif":
            assert doc["runs"][0]["invocations"][0]["executionSuccessful"] is False
            assert [r["ruleId"] for r in doc["runs"][0]["results"]] == ["P1"]
        else:
            assert [r["location"]["path"] for r in doc] == [GOOD]
    elif fmt == "json":
        good, bad = json.loads(out)
        json.dumps([good, bad], ensure_ascii=False).encode("utf-8", "strict")
        assert good["file"] == GOOD and good["verdict"] == "REVIEW"
        assert bad["verdict"] == "ERROR" and bad["structural_findings"] == []
    else:
        assert GOOD in out and "P1" in out


@pytest.mark.parametrize("option", ["--baseline", "--write-baseline"])
def test_unencodable_baseline_destination_is_not_opened(repo, capsys, option):
    assert main(["scan", GOOD, option, BAD, "--format", "json"]) == 1
    out, err = capsys.readouterr()
    [entry] = json.loads(out)
    assert entry["verdict"] == "ERROR" and "UTF-8" in err
    json.dumps(entry, ensure_ascii=False).encode()
    assert BAD not in os.listdir(".")


def test_baseline_rejects_non_unicode_identity(repo, capsys):
    data = {"schema": "lintlang/baseline-v1", "generator": "test",
            "entries": [{"path": BAD, "count": 1, "fingerprint": "0" * 64}]}
    Path("base.json").write_text(json.dumps(data), encoding="utf-8")
    assert main(["scan", GOOD, "--baseline", "base.json", "--format", "json"]) == 1
    assert json.loads(capsys.readouterr().out)[0]["verdict"] == "ERROR"


@pytest.mark.parametrize("fmt", ["json", "terminal", "markdown", "sarif", "gitlab"])
def test_swept_bad_path_is_a_report_failure_even_under_opt_out(repo, capsys, monkeypatch, fmt):
    results = {name: scan_source(SOURCE, name) for name in (BAD, GOOD)}
    monkeypatch.setattr("lintlang.cli.scan_directory", lambda *a, **kw: results)
    status = main(["scan", ".", "--allow-empty", "--allow-uninspected", "--format", fmt])
    out, err = capsys.readouterr()
    assert status == 1
    assert "UTF-8" in err
    (out + err).encode()
    if fmt == "json":
        doc = json.loads(out)
        json.dumps(doc, ensure_ascii=False).encode()
        assert [r["verdict"] for r in doc] == ["ERROR", "REVIEW"]


@pytest.mark.skipif(os.name == "nt", reason="byte filenames require POSIX")
def test_real_byte_filename_cannot_trigger_a_rewrite_or_baseline(repo, capsys):
    name = os.fsdecode(b"bad-\xff.md")
    original = b"# Instructions\n\nDon't be verbose.\n"
    try:
        Path(name).write_bytes(original)
    except OSError as error:
        pytest.skip(f"filesystem does not permit non-UTF-8 filenames: {error}")
    assert main(["scan", name, "--fix"]) == 2
    assert Path(name).read_bytes() == original
    assert main(["scan", ".", "--format", "json", "--write-baseline", "inventory.json"]) == 1
    out, err = capsys.readouterr()
    assert "UTF-8" in err
    assert not Path("inventory.json").exists()
    assert sorted(r["verdict"] for r in json.loads(out)) == ["ERROR", "REVIEW"]


def test_bad_virtual_and_disk_argument_cannot_poison_identity_error(repo, capsys):
    assert main(["scan", BAD, "-", "--stdin-filename", BAD, "--format", "json"]) == 1
    [row] = json.loads(capsys.readouterr().out)
    json.dumps(row, ensure_ascii=False).encode()
    assert row["verdict"] == "ERROR" and "UTF-8" in row["input_error"]


def test_bad_discovery_root_retains_good_input(repo, capsys):
    assert main(["scan", GOOD, "--discover", BAD, "--format", "json", "--allow-empty"]) == 1
    rows = json.loads(capsys.readouterr().out)
    json.dumps(rows, ensure_ascii=False).encode()
    assert sorted(r["verdict"] for r in rows) == ["ERROR", "REVIEW"]


def test_fix_rejects_unencodable_path_before_preparing(repo, capsys, monkeypatch):
    def unexpected(*args, **kw):
        pytest.fail("an unreportable file must never enter the rewrite path")

    monkeypatch.setattr("lintlang.autofix.prepare_fix", unexpected)
    assert main(["scan", BAD, "--fix", "--backup"]) == 2
    assert "UTF-8" in capsys.readouterr().err
