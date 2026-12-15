"""Exercise the actual CLI. Only stdout belongs in the review note."""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from lintlang.cli import main
from lintlang.models import Finding, Severity
from lintlang.review import format_review
from lintlang.scanner import scan_source

ROOT = Path(__file__).resolve().parents[1]
RETRY = ROOT / "examples/real-world/retry-bounds/fixtures/unbounded/retry-example/SKILL.md"
LINK = "https://lintlang.ai/playground?example=rule-h2#workbench"


def run(capsys, *args, status=0):
    assert main(["scan", "--format", "review", *map(str, args)]) == status
    out, err = capsys.readouterr()
    assert out and "PRIVATE" not in out
    return out, err


def test_hand_off_counts_only(tmp_path, capsys):
    paths = []
    for name, body in {
        "good": "system_prompt: PRIVATE",
        "review": "system_prompt: Respond in JSON and Markdown.",
        "bad": "system_prompt: Keep trying until it works.",
        "skip": "settings: {}",
    }.items():
        path = tmp_path / f"PRIVATE-{name}.yaml"
        path.write_text(body)
        paths.append(path)
    missing = tmp_path / "PRIVATE-missing.yaml"
    note, err = run(capsys, *paths, missing, status=1)
    assert "PRIVATE-missing" in err and "Incomplete coverage" in note
    for verdict in ("PASS", "REVIEW", "FAIL", "SKIPPED", "ERROR"):
        assert f"**{verdict}** 1" in note
    assert "H2 · Missing constraints" in note and "H6 · Template format contract violation" in note
    assert "Keep trying" not in note and "JSON" not in note
    assert note.count("https://") == 1 and LINK in note
    assert run(capsys, missing, *reversed(paths), status=1)[0] == note


def test_advisory_and_blocking_use_the_same_note(capsys):
    note, _ = run(capsys, RETRY)
    assert LINK in note and "| critical | 1 |" in note
    assert run(capsys, RETRY, "--fail-on", "fail", status=1)[0] == note
    assert "https:" not in run(capsys, RETRY, "--no-suggestions")[0]
    filtered, _ = run(capsys, RETRY, "--patterns", "H3")
    assert "**PASS**" in filtered and "filters applied" in filtered and LINK not in filtered


def test_no_echo_of_untrusted_fields():
    result = scan_source("system_prompt: Hello", "PRIVATE.yml")
    result.notes = ["PRIVATE"]
    result.structural_findings = [
        Finding("H1", "PRIVATE", Severity.MEDIUM, "PRIVATE", "PRIVATE", "PRIVATE",
                evidence="PRIVATE", sub_id="H1.1](https://PRIVATE)")
    ] * 2
    note = format_review([result], filtered=False, skipped_links=0, suppressed=None, show_example=True)
    assert "Other · Unlisted rule | medium | 2" in note
    assert "Incomplete coverage" in note and "PRIVATE" not in note and "https:" not in note


def test_stdin_and_required_directives(capsys, monkeypatch, tmp_path):
    monkeypatch.setattr("sys.stdin", io.StringIO("Keep trying until it works. PRIVATE"))
    note, _ = run(capsys, "-", "--stdin-filename", "PRIVATE.md")
    assert LINK in note
    path = tmp_path / "PRIVATE.md"
    path.write_text("Use the local cache.")
    note, _ = run(capsys, path, "--require-directive", "Always check PRIVATE.")
    assert "O4 · Missing required directive" in note and "https:" not in note


def test_baseline_and_empty_selection(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    folder = Path("PRIVATE")
    folder.mkdir()
    assert "ERROR" in run(capsys, folder, status=1)[0]
    empty, _ = run(capsys, folder, "--allow-empty")
    assert "Nothing was inspected" in empty and "PASS" not in empty
    path = folder / "PRIVATE.yaml"
    path.write_text("system_prompt: Keep trying until it works.")
    baseline = "PRIVATE-base.json"
    assert "ERROR" in run(capsys, path, "--baseline", baseline, status=1)[0]
    assert LINK in run(capsys, path, "--write-baseline", baseline)[0]
    note, _ = run(capsys, path, "--baseline", baseline)
    assert "suppressed: 1" in note and "**PASS** 1" in note and LINK not in note


def test_skipped_link_is_visible_without_its_name(tmp_path, capsys):
    (tmp_path / "CLAUDE.md").write_text("Use the cache.")
    try:
        (tmp_path / "AGENTS.md").symlink_to("PRIVATE.md")
    except OSError:
        pytest.skip("symlinks unavailable")
    note, _ = run(capsys, "--discover", tmp_path)
    assert "Incomplete coverage" in note and "AGENTS.md" not in note


def test_installed_skill_example_matches_the_retry_fixture(capsys):
    import json

    skill = (ROOT / "skills/lintlang/SKILL.md").read_text(encoding="utf-8")
    intro, body = skill.split("## Resolve a runner", 1)
    assert LINK in intro
    note = body.split("## A review note for someone else", 1)[1].split("## ", 1)[0]
    assert main(["scan", "--format", "json", "--", str(RETRY)]) == 0
    [report] = json.loads(capsys.readouterr().out)
    [finding] = report["structural_findings"]
    assert not report["not_inspected"]
    assert f"1 {report['verdict']} · {finding['code']} {finding['severity']} × 1" in note
    assert LINK in note and LINK in run(capsys, RETRY)[0]
