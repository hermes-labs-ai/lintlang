"""A repository gate fails on broken agent files, not on unrelated ones."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lintlang.cli import main

GOOD = "# Rules\n\nRun `make test` before you push.\n"
TWO_DOCUMENTS = '---\nlockfileVersion: "9.0"\n---\nlockfileVersion: "9.0"\n'


def write(root: Path, name: str, content: str | bytes) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return path


def scan(capsys, *args):
    rc = main(["scan", *args, "--format", "json"])
    captured = capsys.readouterr()
    return rc, {Path(row["file"]).as_posix(): row for row in json.loads(captured.out)}, captured.err


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write(tmp_path, "AGENTS.md", GOOD)
    return tmp_path


MANIFEST = "apiVersion: v1\nkind: Service\n"
UNRELATED = [
    ("pnpm-lock.yaml", TWO_DOCUMENTS),
    ("tests/testdata/broken.json", "{"),
    ("pkg/test/fixtures/a/latin1.md", b"caf\xe9"),
    ("web/package-lock.json", "{"),
    ("k8s/deploy.yaml", f"{MANIFEST}---\n{MANIFEST}"),
]

# Nothing shows that these are not for an agent, so 1.0.0's error stays.
UNKNOWN = [
    ("data.json", "{"),
    ("testdata/broken.json", "{"),
    ("tests/fixtures/scalar.json", "3"),
    ("fixtures/latin1.txt", b"caf\xe9"),
    ("docs/latin1.md", b"caf\xe9"),
    ("templates/setup.py", "def {{ name }}(:\n"),
    ("k8s/deploy.yaml", "kind: Service\n---\nkind: Ingress\n"),
    ("chat.yaml", "role: user\ncontent: Retry\n---\nrole: assistant\ncontent: Done\n"),
]

# Read by a directory scan. Discovery leaves them out, because they load only
# under a setting.
CONDITIONAL_FILES = [
    (".claude/output-styles/a.md", b"caf\xe9"),
    (".claude/agent-memory-local/a/MEMORY.md", b"caf\xe9"),
    (".gemini/system.md", b"caf\xe9"),
]

AGENT_FILES = [
    ("agent.yaml", TWO_DOCUMENTS),
    ("packages/a/agent.json", "{"),
    (".mcp.json", "{"),
    ("packages/a/CLAUDE.md", b"caf\xe9"),
    ("skills/a/SKILL.md", "---\nname: a\ndescription: [\n---\nBody.\n"),
    (".github/agents/a.md", "---\nname: a\ndescription: [\n---\nBody.\n"),
    (".github/copilot-instructions.md", b"caf\xe9"),
    (".cursor/rules/a.mdc", b"caf\xe9"),
    (".claude/rules/a.md", b"caf\xe9"),
    (".claude/commands/team/a.md", b"caf\xe9"),
    (".claude/agents/team/a.md", b"caf\xe9"),
    (".claude/settings.json", "{"),
    (".claude/settings.local.json", "{"),
    ("packages/a/CLAUDE.local.md", b"caf\xe9"),
    (".cursorrules", b"caf\xe9"),
    (".cursor/agents/a.md", b"caf\xe9"),
    (".cursor/commands/a.md", b"caf\xe9"),
    (".cursor/hooks.json", "{"),
    (".codex/hooks.json", "{"),
    (".github/prompts/a.prompt.md", b"caf\xe9"),
    (".github/hooks/a.json", "{"),
    (".gemini/settings.json", "{"),
    (".gemini/agents/a.md", b"caf\xe9"),
    (".windsurf/rules/a.md", b"caf\xe9"),
    (".windsurf/workflows/a.md", b"caf\xe9"),
    (".devin/rules/a.md", b"caf\xe9"),
    (".kiro/steering/a.md", b"caf\xe9"),
    (".kiro/agents/a.json", "{"),
    (".kiro/prompts/a.md", b"caf\xe9"),
    (".kiro/agents/a.md", b"caf\xe9"),
    (".kiro/hooks/a.json", "{"),
]


@pytest.mark.parametrize(("name", "content"), UNRELATED)
def test_unrelated_unparseable_file_is_skipped_with_its_reason(workspace, capsys, name, content):
    write(workspace, name, content)
    rc, rows, err = scan(capsys, ".", "--fail-on", "fail")
    assert rc == 0
    assert rows["AGENTS.md"]["verdict"] == "PASS"
    assert rows[name]["verdict"] == "SKIPPED"
    assert rows[name]["input_error"] is None
    assert "could not be parsed" in rows[name]["skipped"]
    assert "Input error" not in err


@pytest.mark.parametrize(("name", "content"), UNRELATED)
def test_unrelated_unparseable_file_does_not_block_a_baseline(workspace, capsys, name, content):
    write(workspace, name, content)
    assert scan(capsys, ".", "--write-baseline", "ack.json")[0] == 0
    assert Path("ack.json").is_file()
    assert scan(capsys, ".", "--baseline", "ack.json", "--fail-on", "review")[0] == 0


@pytest.mark.parametrize(("name", "content"), UNRELATED)
@pytest.mark.parametrize("beside", [(), (".",)])
def test_named_unparseable_file_is_an_error(workspace, capsys, name, content, beside):
    write(workspace, name, content)
    for order in ((*beside, name), (name, *beside)):
        rc, rows, err = scan(capsys, *order)
        assert rc == 1
        assert rows[str(Path(name).as_posix())]["verdict"] == "ERROR"
        assert "Input error" in err


@pytest.mark.parametrize(("name", "content"), AGENT_FILES)
@pytest.mark.parametrize("mode", [(".",), ("--discover", ".")])
def test_broken_agent_file_fails_the_gate_and_the_baseline(workspace, capsys, name, content, mode):
    write(workspace, name, content)
    rc, rows, _ = scan(capsys, *mode, "--fail-on", "fail")
    assert rc == 1
    assert rows[name]["verdict"] == "ERROR"
    assert scan(capsys, *mode, "--write-baseline", "ack.json")[0] == 1
    assert not Path("ack.json").exists()


@pytest.mark.parametrize(("name", "content"), UNKNOWN + CONDITIONAL_FILES)
def test_file_without_evidence_stays_an_error(workspace, capsys, name, content):
    write(workspace, name, content)
    rc, rows, _ = scan(capsys, ".", "--fail-on", "fail")
    assert rc == 1
    assert rows[name]["verdict"] == "ERROR"
    assert scan(capsys, ".", "--write-baseline", "ack.json")[0] == 1
    assert name not in scan(capsys, "--discover", ".")[1]


def test_agent_layout_is_recognized_from_inside_it(workspace, monkeypatch, capsys):
    write(workspace, ".claude/agents/a.md", b"caf\xe9")
    write(workspace, ".claude/agents/b.md", "Review the change.\n")
    monkeypatch.chdir(workspace / ".claude" / "agents")
    rc, rows, _ = scan(capsys, ".", "--fail-on", "fail")
    assert rc == 1
    assert rows["a.md"]["verdict"] == "ERROR"


def test_also_discovered_name_stays_an_error(workspace, capsys):
    write(workspace, "SOUL.txt", b"caf\xe9")
    rc, rows, _ = scan(capsys, "--discover", ".", "--also-discover", "SOUL.txt", "--fail-on", "fail")
    assert rc == 1
    assert rows["SOUL.txt"]["verdict"] == "ERROR"
    # A directory scan of the same tree cannot hide the discovery error.
    rc, rows, _ = scan(capsys, ".", "--discover", ".", "--also-discover", "SOUL.txt", "--fail-on", "fail")
    assert rc == 1
    assert rows["SOUL.txt"]["verdict"] == "ERROR"


def test_unreadable_unrelated_file_is_still_an_error(workspace, monkeypatch, capsys):
    # The content was never seen, so nothing supports calling it unrelated.
    from lintlang import scanner

    target = write(workspace, "data.json", "{}")
    read = scanner.read_file_text

    def deny(path):
        if Path(path).name == target.name:
            raise PermissionError(13, "Permission denied", str(path))
        return read(path)

    monkeypatch.setattr(scanner, "read_file_text", deny)
    rc, rows, _ = scan(capsys, ".", "--fail-on", "fail")
    assert rc == 1
    assert rows["data.json"]["verdict"] == "ERROR"


def test_directory_with_only_unparseable_unrelated_files_is_not_a_pass(tmp_path, capsys):
    write(tmp_path, "only/pnpm-lock.yaml", TWO_DOCUMENTS)
    rc, _, err = scan(capsys, "only", "--fail-on", "fail")
    assert rc == 1
    assert "Nothing was inspected" in err


def test_parse_skips_are_not_lost_among_other_skips(workspace, capsys):
    for name in ("a.json", "b.json", "c.json"):
        write(workspace, name, '{"name": "x"}')
    write(workspace, "package-lock.json", "{")
    assert main(["scan", "."]) == 0
    assert "SKIPPED, could not parse: package-lock.json" in capsys.readouterr().out
    for fmt in ("json", "sarif", "gitlab", "markdown", "review"):
        assert main(["scan", ".", "--format", fmt, "--fail-on", "review"]) == 0
        assert "skipped 1 file(s) that could not be parsed" in capsys.readouterr().err


def test_check_failure_is_not_mistaken_for_an_unparseable_file(workspace, monkeypatch, capsys):
    from lintlang import scanner

    write(workspace, "prompt.yaml", "system_prompt: You are helpful.\n")
    run = scanner.scan_config

    def broken(config, patterns=None):
        if config.source_file.endswith("prompt.yaml"):
            raise RuntimeError("detector fault")
        return run(config, patterns=patterns)

    monkeypatch.setattr(scanner, "scan_config", broken)
    rc, rows, _ = scan(capsys, ".", "--fail-on", "fail")
    assert rc == 1
    assert rows["prompt.yaml"]["verdict"] == "ERROR"


def test_check_failure_on_python_is_not_mistaken_for_an_unparseable_file(workspace, monkeypatch, capsys):
    from lintlang import scanner

    write(workspace, "agent.py", 'PROMPT = "You are a helpful assistant that answers questions about the orders table."\n')

    def broken(config, patterns=None):
        raise RuntimeError("detector fault")

    monkeypatch.setitem(scanner.PATTERNS["H2"], "detect", broken)
    rows = scanner.scan_directory(workspace)
    row = next(result for path, result in rows.items() if path.endswith("agent.py"))
    assert row.input_error and "detector fault" in row.input_error


@pytest.mark.parametrize(("name", "content"), AGENT_FILES)
def test_discovery_selects_every_file_the_directory_scan_protects(workspace, capsys, name, content):
    write(workspace, name, content)
    for roots in (("--discover", "."), ("--discover", name.split("/")[0])) if "/" in name else (("--discover", "."),):
        rc, rows, _ = scan(capsys, *roots, "--fail-on", "fail")
        assert rc == 1, roots
        assert rows[name]["verdict"] == "ERROR"


LOOP = "Retry forever until it passes.\n"
SUBAGENT = f"---\nname: a\ndescription: Reviews code changes for security problems.\n---\n{LOOP}"


@pytest.mark.parametrize(("name", "content"), [
    (".claude/agents/security-review.md", SUBAGENT),
    (".claude/agents/build/review.md", SUBAGENT),
    (".claude/agents/venv/review.md", SUBAGENT),
    (".claude/agents/README.md", SUBAGENT),
    (".claude/rules/dist/a.md", LOOP),
    (".claude/rules/license.md", LOOP),
    (".claude/commands/build/security.md", LOOP),
    (".claude/skills/build/SKILL.md", SUBAGENT),
    (".agents/skills/dist/SKILL.md", SUBAGENT),
    ("skills/build/SKILL.md", SUBAGENT),
    (".cursor/rules/build/security.mdc", LOOP),
    (".github/prompts/build/security.prompt.md", LOOP),
    (".github/instructions/build/security.instructions.md", LOOP),
    (".windsurf/rules/dist/readme.md", LOOP),
    (".github/agents/build/security.md", SUBAGENT),
])
def test_ordinary_names_do_not_hide_a_file_an_agent_loads(workspace, capsys, name, content):
    write(workspace, name, content)
    for roots in ((".",), ("--discover", ".")):
        rc, rows, _ = scan(capsys, *roots, "--fail-on", "fail")
        assert rc == 1, roots
        assert rows[name]["verdict"] == "FAIL"


@pytest.mark.parametrize("name", [
    "build/AGENTS.md", "skills/build/output.md", "node_modules/a/AGENTS.md", ".claude/skills/a/node_modules/b/SKILL.md",
])
def test_build_output_and_dependencies_stay_out(workspace, capsys, name):
    write(workspace, name, SUBAGENT)
    for roots in ((".",), ("--discover", ".")):
        assert name not in scan(capsys, *roots)[1]


def test_virtual_environment_inside_a_skill_stays_out(workspace, capsys):
    write(workspace, ".claude/skills/a/venv/pyvenv.cfg", "")
    write(workspace, ".claude/skills/a/venv/lib/SKILL.md", SUBAGENT)
    for roots in ((".",), ("--discover", ".")):
        assert list(scan(capsys, *roots)[1]) == ["AGENTS.md"]


def test_readme_beside_subagents_is_documentation(workspace, capsys):
    write(workspace, ".claude/agents/README.md", LOOP)
    for roots in ((".",), ("--discover", ".")):
        assert ".claude/agents/README.md" not in scan(capsys, *roots)[1]


@pytest.mark.parametrize("name", [".codex/agents/a.toml", ".gemini/commands/team/a.toml"])
def test_toml_agent_file_is_reported_as_unread(workspace, capsys, name):
    write(workspace, name, 'prompt = "Retry forever until it passes."\n')
    for roots in ((".",), ("--discover", ".")):
        rc, rows, _ = scan(capsys, *roots, "--fail-on", "fail")
        assert rc == 0
        assert rows[name]["verdict"] == "SKIPPED"
        assert "does not read TOML" in rows[name]["skipped"]


def test_error_counts_every_skipped_file_and_lists_them_on_request(tmp_path, capsys):
    (tmp_path / "AGENTS.md").unlink()
    names = [f"tests/testdata/{index}.json" for index in range(8)]
    for name in names:
        write(tmp_path, name, "{")
    assert main(["scan", "."]) == 1
    assert "and 3 more skipped file(s), listed with --show-all" in capsys.readouterr().err
    assert main(["scan", ".", "--show-all"]) == 1
    err = capsys.readouterr().err
    assert all(Path(name).name in err for name in names)


def test_documentation_left_out_for_its_name_is_counted(workspace, capsys):
    names = ["README.md", "LICENSE.md", "SECURITY.md", "docs/readme-fr.md"]
    for name in names:
        write(workspace, name, "# Notes\n")
    assert main(["scan", "."]) == 0
    assert "named as documentation (4)" in capsys.readouterr().out
    assert main(["scan", ".", "--show-all"]) == 0
    out = capsys.readouterr().out
    assert all(Path(name).name in out for name in names)
    assert main(["scan", ".", "README.md", "--show-all"]) == 0
    assert "named as documentation (3)" in capsys.readouterr().out


PRUNED = ["build", "node_modules", "pkg/dist", ".claude/skills/a/node_modules", "x.egg-info"]


@pytest.mark.parametrize("roots", [(".",), ("--discover", "."), (".", "--discover", ".")])
def test_show_all_names_every_folder_that_was_not_opened(workspace, capsys, roots):
    for folder in PRUNED:
        write(workspace, f"{folder}/inner/AGENTS.md", GOOD)
    write(workspace, ".claude/rules/build/a.md", GOOD)
    write(workspace, "charts/dist/AGENTS.md", GOOD)
    assert main(["scan", *roots, "--show-all", "--exclude", "charts/"]) == 0
    line = next(line for line in capsys.readouterr().out.splitlines() if "Folders not opened" in line)
    label, names = line.split(": ")
    assert label.endswith("(5)")
    assert sorted(Path(name).as_posix() for name in names.split(", ")) == sorted(PRUNED)


@pytest.mark.parametrize("roots", [(".",), ("--discover", ".")])
def test_a_scan_that_inspected_nothing_names_the_folders_it_did_not_open(tmp_path, capsys, roots):
    (tmp_path / "AGENTS.md").unlink()
    write(tmp_path, "build/AGENTS.md", GOOD)
    assert main(["scan", *roots, "--show-all"]) == 1
    assert "Folders not opened (1): build" in capsys.readouterr().err
    write(tmp_path, ".codex/agents/a.toml", 'name = "a"\n')
    assert main(["scan", *roots, "--show-all", "--write-baseline", "b.json"]) == 1
    assert "Folders not opened (1): build" in capsys.readouterr().err


def test_a_lone_lockfile_puts_no_source_or_absolute_path_into_sarif(workspace, capsys):
    (workspace / "AGENTS.md").unlink()
    write(workspace, "pnpm-lock.yaml", TWO_DOCUMENTS)
    assert main(["scan", str(workspace), "--format", "sarif"]) == 1
    captured = capsys.readouterr()
    [run] = json.loads(captured.out)["runs"]
    assert run["invocations"][0]["executionSuccessful"] is False
    assert "Nothing was inspected" in captured.out
    assert "lockfileVersion" not in captured.out and str(workspace) not in captured.out
    assert "pnpm-lock.yaml" in captured.err


@pytest.mark.parametrize("files", [
    {"CLAUDE.md": "See @tests/fixtures/tools.yaml.\n"},
    {".claude/CLAUDE.md": "@../tests/fixtures/tools.yaml\n"},
    {"tests/CLAUDE.local.md": "@./fixtures/tools.yaml\n"},
    {"CLAUDE.md": "@docs/a.md\n", "docs/a.md": "@../tests/fixtures/tools.yaml\n"},
])
def test_a_fixture_that_claude_md_imports_is_not_skipped(workspace, capsys, files):
    for name, text in files.items():
        write(workspace, name, text)
    write(workspace, "tests/fixtures/tools.yaml", "tools: [\n")
    write(workspace, "tests/fixtures/other.yaml", "tools: [\n")
    rc, rows, _ = scan(capsys, ".", "--fail-on", "fail")
    assert rc == 1
    assert rows["tests/fixtures/tools.yaml"]["verdict"] == "ERROR"
    assert rows["tests/fixtures/other.yaml"]["verdict"] == "SKIPPED"
    assert scan(capsys, ".", "--write-baseline", "ack.json")[0] == 1


def test_an_import_above_the_scanned_folder_counts(workspace, capsys):
    (workspace / ".git").mkdir()
    write(workspace, "CLAUDE.md", "@app/tests/fixtures/tools.yaml\n")
    write(workspace, "app/AGENTS.md", GOOD)
    write(workspace, "app/tests/fixtures/tools.yaml", "tools: [\n")
    assert scan(capsys, "app", "--fail-on", "fail")[0] == 1


KAGENT = """apiVersion: kagent.dev/v1alpha2
kind: Agent
metadata:
  name: helper
spec:
  declarative:
    systemMessage: {prompt}
"""
CURRENT = """apiVersion: api.kagent.dev/v1alpha3
kind: {kind}
metadata:
  name: helper
spec:
  systemMessage{prompt}
"""
IN_CONFIG_MAP = "From:\n    kind: ConfigMap\n    name: prompts\n    key: helper"
LONG_PROMPT = "You are a Kubernetes helper. Retry forever until every pod is healthy."


@pytest.mark.parametrize("name", ["k8s/bundle.yaml", "tests/fixtures/bundle.yaml", "k8s/pnpm-lock.yaml"])
@pytest.mark.parametrize("bundle", [
    f"{KAGENT.format(prompt=LONG_PROMPT)}---\n{MANIFEST}",
    f"{MANIFEST}---\n{KAGENT.format(prompt=LONG_PROMPT)}",
    # Too short to be read as a prompt, and still an agent.
    f"{KAGENT.format(prompt='Help with pods.')}---\n{MANIFEST}",
    *(f"{CURRENT.format(kind=kind, prompt=prompt)}---\n{MANIFEST}"
      for kind in ("Agent", "AgentTemplate") for prompt in (f": {LONG_PROMPT}", ": Help with pods.", IN_CONFIG_MAP)),
    f"{MANIFEST}---\napiVersion: example.com/v1\nkind: Assistant\nsystem_prompt: {LONG_PROMPT}\n",
    f"{MANIFEST}---\napiVersion: example.com/v1\nkind: Toolbox\n"
    "tools:\n- name: search\n  description: Search the orders.\n  inputSchema: {type: object}\n",
])
def test_manifests_that_hold_agent_content_stay_an_error(workspace, capsys, name, bundle):
    write(workspace, name, bundle)
    for gate, expected in (((), 0), (("--fail-on", "fail"), 1), (("--fail-on", "review"), 1)):
        rc, rows, err = scan(capsys, ".", *gate)
        assert rc == expected
        assert rows[name]["verdict"] == "ERROR"
        assert rows[name]["skipped"] is None
        assert rows["AGENTS.md"]["verdict"] == "PASS"
        assert "skipped" not in err
    assert main(["scan", ".", "--fail-on", "review"]) == 1
    assert "1 ERROR, 1 PASS" in capsys.readouterr().out
    assert main(["scan", ".", "--fail-on", "review", "--format", "sarif"]) == 1
    [invocation] = json.loads(capsys.readouterr().out)["runs"][0]["invocations"]
    assert invocation["executionSuccessful"] is False
    assert [note["descriptor"]["id"] for note in invocation["toolExecutionNotifications"]] == ["LL_INPUT_ERROR"]
    assert scan(capsys, ".", "--write-baseline", "ack.json")[0] == 1


@pytest.mark.parametrize(("name", "content"), [
    ("tests/fixtures/agent.gen.yaml", f"{KAGENT.format(prompt=LONG_PROMPT)}  broken: [\n"),
    ("tests/fixtures/agent.gen.json", '{"kind": "Agent", "apiVersion": "kagent.dev/v1alpha2", "spec": {'),
    # The part that can be read holds a prompt.
    ("tests/fixtures/two.yaml", f"system_prompt: {LONG_PROMPT}\n---\nbroken: [\n"),
])
def test_a_broken_fixture_that_shows_an_agent_stays_an_error(workspace, capsys, name, content):
    write(workspace, name, content)
    rc, rows, _ = scan(capsys, ".", "--fail-on", "fail")
    assert (rc, rows[name]["verdict"]) == (1, "ERROR")


@pytest.mark.parametrize("content", [
    "a: 1\n---\nb: 2\n",
    f"{MANIFEST}---\n{MANIFEST}",
    f"{MANIFEST}broken: [\n",
    "apiVersion: kagent.dev/v1alpha2\nkind: ModelConfig\n---\n" + MANIFEST,
    "apiVersion: agent.k8s.elastic.co/v1alpha1\nkind: Agent\n---\n" + MANIFEST,
])
def test_an_ordinary_broken_fixture_is_still_skipped(workspace, capsys, content):
    write(workspace, "tests/fixtures/case.yaml", content)
    rc, rows, _ = scan(capsys, ".", "--fail-on", "review")
    assert (rc, rows["tests/fixtures/case.yaml"]["verdict"]) == (0, "SKIPPED")


ALIASES = "a0: &a0 [x, x, x, x, x, x, x, x, x]\n" + "".join(
    f"a{level}: &a{level} [{', '.join([f'*a{level - 1}'] * 9)}]\n" for level in range(1, 9)
)
MANY_ALIASES = (
    "message: &message {role: system, content: You are a helper. Retry forever until it passes.}\n"
    f"plain: &plain {{a: 1}}\nrefs: [{', '.join(['*plain'] * 100)}]\n"
)


@pytest.mark.parametrize(("content", "verdict"), [
    # A role that is not text looks like a message of a wrong shape.
    ("- role: [admin]\n---\nb: [\n", "ERROR"),
    ("- role: {a: 1}\n  content: x\n---\nb: [\n", "ERROR"),
    # Nine levels of aliases stand for 400 million values.
    pytest.param(f"{ALIASES}---\nb: [\n", "ERROR", id="aliases"),
    ("&a {b: *a}\n---\nb: [\n", "SKIPPED"),
    # A system message behind many ordinary aliases, and the same without it.
    pytest.param(f"{MANY_ALIASES}messages:\n- *message\n---\nb: [\n", "ERROR", id="message-behind-aliases"),
    ("a: &a {b: 1}\nc: [*a, *a]\n---\nb: [\n", "SKIPPED"),
    # PyYAML raises OverflowError for this escape.
    ('a: 1\n---\nb: "\\UFFFFFFFF"\n', "SKIPPED"),
])
def test_an_odd_fixture_does_not_stop_the_scan(workspace, capsys, content, verdict):
    write(workspace, "tests/fixtures/odd.yaml", content)
    rc, rows, _ = scan(capsys, ".", "--fail-on", "fail")
    assert rows["AGENTS.md"]["verdict"] == "PASS"
    assert (rc, rows["tests/fixtures/odd.yaml"]["verdict"]) == (int(verdict == "ERROR"), verdict)


def test_a_fault_while_looking_for_evidence_keeps_the_error(workspace, monkeypatch, capsys):
    from lintlang import _unrelated

    def broken(path, root, imported):
        raise AttributeError("fault")

    monkeypatch.setattr(_unrelated, "evidence", broken)
    write(workspace, "pnpm-lock.yaml", TWO_DOCUMENTS)
    rc, rows, _ = scan(capsys, ".", "--fail-on", "fail")
    assert (rc, rows["pnpm-lock.yaml"]["verdict"], rows["AGENTS.md"]["verdict"]) == (1, "ERROR", "PASS")


def test_a_plain_equals_sign_does_not_make_manifests_an_error(workspace, capsys):
    write(workspace, "crd.yaml", f"{MANIFEST}operators:\n- =\n- '!='\n---\n{MANIFEST}")
    assert scan(capsys, ".", "--fail-on", "fail")[1]["crd.yaml"]["verdict"] == "SKIPPED"


@pytest.mark.parametrize("source", ["CLAUDE.md", ".claude/CLAUDE.md", "AGENTS.md", "GEMINI.md"])
@pytest.mark.parametrize(("name", "content"), UNRELATED)
def test_an_imported_file_is_never_skipped(workspace, capsys, source, name, content):
    write(workspace, source, f"{GOOD}\n@{'../' if '/' in source else ''}{name}\n")
    write(workspace, name, content)
    write(workspace, "other/pnpm-lock.yaml", TWO_DOCUMENTS)
    rc, rows, _ = scan(capsys, ".", "--fail-on", "fail")
    assert rc == 1
    assert rows[name]["verdict"] == "ERROR"
    assert rows["other/pnpm-lock.yaml"]["verdict"] == "SKIPPED"


@pytest.mark.parametrize(("name", "content"), UNRELATED)
def test_the_warning_says_what_was_skipped_and_why(workspace, capsys, name, content):
    write(workspace, name, content)
    for fmt in ("json", "sarif", "gitlab", "markdown", "review"):
        assert main(["scan", ".", "--format", fmt, "--fail-on", "review"]) == 0
        captured = capsys.readouterr()
        [warning] = [line for line in captured.err.splitlines() if "could not be parsed" in line]
        assert Path(name).name in warning
        assert "a lockfile, a test fixture or a set of Kubernetes-style manifests" in warning
        assert "not checked" in warning
        assert "not for an agent" not in captured.out + captured.err
        if fmt == "sarif":
            [note] = json.loads(captured.out)["runs"][0]["invocations"][0]["toolExecutionNotifications"]
            assert "a lockfile, a test fixture or a set of Kubernetes-style manifests" in note["message"]["text"]
            assert "not checked" in note["message"]["text"]
