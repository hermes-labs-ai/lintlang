"""Python input must never silently remove bytes before AST inspection."""

import io
import json
from codecs import BOM_UTF8
from pathlib import Path
from types import SimpleNamespace

import pytest

from lintlang.cli import main
from lintlang.extractors import extract_from_python, extract_from_python_file

SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "python_utf8_sig.py"


def scan_bytes(raw, kind, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    if kind == "stdin":
        monkeypatch.setattr("sys.stdin", SimpleNamespace(buffer=io.BytesIO(raw)))
        inputs = ["-", "--stdin-filename", "agent.py"]
    else:
        (tmp_path / "agent.py").write_bytes(raw)
        inputs = ["agent.py" if kind == "file" else "."]
    code = main(["scan", *inputs, "--format", "json", "--fail-on", "fail"])
    [result] = json.loads(capsys.readouterr().out)
    assert result["file"] == "agent.py"
    return code, result


@pytest.mark.parametrize("kind", ["file", "directory", "stdin"])
@pytest.mark.parametrize(
    "raw",
    [
        b'PROMPT = "You are a helpful assistant. Respond in JSON with a concise \xffsummary."\n',
        b"# coding: latin-1\n# caf\xe9\n",
        b"\x89PNG\r\n\x1a\n",
        "pass\n".encode("utf-16"),
        "pass\n".encode("utf-16-be"),
        "pass\n".encode("utf-32-le"),
    ],
    ids=["prompt", "legacy-cookie", "binary", "utf16", "utf16be", "utf32le"],
)
def test_unreadable_python_never_passes(raw, kind, tmp_path, monkeypatch, capsys):
    code, result = scan_bytes(raw, kind, tmp_path, monkeypatch, capsys)
    assert code == 1
    assert result["verdict"] == "ERROR"
    assert "UTF-8" in result["input_error"]


@pytest.mark.parametrize("kind", ["file", "directory", "stdin"])
def test_python_bom_preserves_scan(kind, tmp_path, monkeypatch, capsys):
    raw = SAMPLE.read_bytes()
    assert raw.startswith(BOM_UTF8)
    expected = scan_bytes(raw[len(BOM_UTF8):], kind, tmp_path, monkeypatch, capsys)
    assert expected[0] == 0
    assert expected[1]["inspected"]["python_prompts"] == 1
    assert scan_bytes(raw, kind, tmp_path, monkeypatch, capsys) == expected


def test_only_one_leading_bom_is_removed():
    text = 'PROMPT = "You are a translator. Respond in JSON with a concise summary of café\ufeff日本語."\n'
    [prompt] = extract_from_python("\ufeff" + text).prompts
    assert "café\ufeff日本語" in prompt.text
    assert prompt.line_start == 1
    assert extract_from_python("\ufeff\ufeff" + text).parse_errors


def test_template_retains_content_and_location():
    [prompt] = extract_from_python_file(SAMPLE).prompts
    assert "日本語" in prompt.text
    assert prompt.line_start == 3


def test_source_encoding_comments_do_not_select_a_decoder(tmp_path):
    path = tmp_path / "agent.py"
    path.write_bytes(b"# coding: latin-1\n" + SAMPLE.read_bytes()[len(BOM_UTF8):])
    [prompt] = extract_from_python_file(path).prompts
    assert "日本語" in prompt.text
