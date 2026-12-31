"""Read-only GitHub workflow rendering and drift checks."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from lintlang.cli import main

INIT = ("init", "--github")
WORKFLOW = Path(".github/workflows/lintlang.yml")
TARGET = "private target.md"
RULE = "Always check private records."
PREVIEW = ("--cross-file-preview", "--path", TARGET, "--require-directive", RULE)


@pytest.fixture(autouse=True)
def repository(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path(".git").mkdir()
    Path("AGENTS.md").write_text("Check the output.\n", encoding="utf-8")
    Path(TARGET).write_text("private source text\n", encoding="utf-8")
    for name in ("alpha", "beta"):
        Path(name).mkdir()
        (Path(name) / "TOOLS.md").write_text(RULE + "\n", encoding="utf-8")
    yield
    assert not list(Path(".git").iterdir())


def _render(capsys, options):
    assert main([*INIT, *options, "--stdout"]) == 0
    return capsys.readouterr().out


def _check(capsys, options, expected):
    assert main([*INIT, *options, "--check"]) == expected
    output = capsys.readouterr()
    for text in (TARGET, RULE, "private source text", "private workflow text", "hermes-labs-ai/lintlang@"):
        assert text not in output.out + output.err


@pytest.mark.parametrize("options", [
    (),
    ("--path", "AGENTS.md", "--path", TARGET),
    (*PREVIEW, "--advisory"),
    ("--cross-file-preview", "--independent-roots", "--path", "alpha", "--path", "beta",
     "--also-discover", "TOOLS.md", "--require-directive", RULE),
])
def test_render_matches_normal_write_and_check_accepts_crlf_without_rewriting(capsys, options):
    rendered = _render(capsys, options)
    assert "jobs" in yaml.safe_load(rendered)
    _check(capsys, options, 1)
    assert not Path(".github").exists()

    assert main([*INIT, *options]) == 0
    capsys.readouterr()
    path = WORKFLOW.with_name("lintlang-advisory.yml") if "--advisory" in options else WORKFLOW
    assert path.read_text(encoding="utf-8") == rendered
    _check(capsys, options, 0)
    original = rendered.replace("\n", "\r\n").encode()
    path.write_bytes(original)
    before = path.stat()
    _check(capsys, options, 0)
    assert path.read_bytes() == original
    assert path.stat().st_mtime_ns == before.st_mtime_ns
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize("state", ["different", "invalid-utf8", "directory", "symlink"])
def test_stdout_ignores_destination_and_check_rejects_drift_or_unsafe_targets(capsys, state, monkeypatch):
    rendered = _render(capsys, PREVIEW)
    WORKFLOW.parent.mkdir(parents=True)
    if state == "symlink":
        # A matching file through a link is still not a valid destination.
        target = Path("other.yml").resolve()
        target.write_bytes(rendered.encode())
        try:
            WORKFLOW.symlink_to(target)
        except OSError as error:
            if getattr(error, "winerror", None) == 1314:
                pytest.skip("Windows symlink privilege unavailable")
            raise
    elif state == "directory":
        WORKFLOW.mkdir()
    else:
        WORKFLOW.write_bytes(b"private workflow text\n" if state == "different" else b"\xff")

    before = WORKFLOW.lstat()

    def reject_destination(method):
        def checked(path, *args, **kwargs):
            assert path.name != WORKFLOW.name
            return method(path, *args, **kwargs)
        return checked

    with monkeypatch.context() as guard:
        for method in ("stat", "lstat", "open"):
            guard.setattr(Path, method, reject_destination(getattr(Path, method)))
        assert _render(capsys, PREVIEW) == rendered
    _check(capsys, PREVIEW, 1)
    after = WORKFLOW.lstat()
    assert (after.st_ino, after.st_size, after.st_mtime_ns) == (before.st_ino, before.st_size, before.st_mtime_ns)
    assert list(WORKFLOW.parent.iterdir()) == [WORKFLOW]
    if state == "symlink":
        assert WORKFLOW.is_symlink() and target.read_bytes() == rendered.encode()


@pytest.mark.parametrize("mode", ["--stdout", "--check"])
@pytest.mark.parametrize("options", [
    ("--path", TARGET, "--path", "missing.md"),
    ("--cross-file-preview", "--independent-roots", "--path", "alpha", "--path", "./alpha"),
    ("--cross-file-preview", "--path", TARGET, "--require-directive", "${{ github.ref }}"),
    ("--require-directive", RULE),
])
def test_read_only_modes_validate_inputs_before_rendering(capsys, mode, options):
    assert main([*INIT, *options, mode]) != 0
    assert not capsys.readouterr().out
    assert not Path(".github").exists()


@pytest.mark.parametrize("modes", [("--force", "--stdout"), ("--force", "--check"), ("--stdout", "--check")])
def test_modes_are_mutually_exclusive(modes):
    with pytest.raises(SystemExit) as exc:
        main([*INIT, *modes])
    assert exc.value.code == 2
    assert not Path(".github").exists()


def test_check_preserves_existing_cross_file_preview_abbreviation(capsys):
    assert _render(capsys, ("--c", *PREVIEW[1:])) == _render(capsys, PREVIEW)


@pytest.mark.parametrize(("options", "old_pin"), [
    ((), "cdc8a88c1fb212a5384728ab0a2f5e4ca74107c9 # v0.10.0"),
    (("--advisory",), "cdc8a88c1fb212a5384728ab0a2f5e4ca74107c9 # v0.10.0"),
    (PREVIEW, "10561e8f45db1058776a17f800025090bf342476 # unreleased main preview"),
])
def test_workflow_from_an_older_cli_drifts_until_force_updates_it(capsys, options, old_pin):
    rendered = _render(capsys, options)
    current = "ae37a92399350e66dcc2110d6d97373264a1a151 # v1.0.0"
    assert rendered.count(f"hermes-labs-ai/lintlang@{current}") == 1
    old = rendered.replace(current, old_pin)
    if options == ("--advisory",):
        # The 1.0.0 CLI left this out unless --cross-file-preview was set.
        summary = '          job-summary: "false"\n'
        assert old.count(summary) == 1
        old = old.replace(summary, "")
    path = WORKFLOW.with_name("lintlang-advisory.yml") if "--advisory" in options else WORKFLOW
    path.parent.mkdir(parents=True)
    path.write_text(old, encoding="utf-8")

    _check(capsys, options, 1)
    assert main([*INIT, *options]) == 1
    assert "--stdout" in capsys.readouterr().err
    assert _render(capsys, options) == rendered
    assert path.read_text(encoding="utf-8") == old

    assert main([*INIT, *options, "--force"]) == 0
    capsys.readouterr()
    assert path.read_text(encoding="utf-8") == rendered
    _check(capsys, options, 0)
