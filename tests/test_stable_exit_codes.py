"""What blocked in 1.0.0 still blocks, unless the file has nothing to do with agents."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lintlang.cli import main
from lintlang.scanner import scan_directory

LOOP = "Retry forever until it passes.\n"
TWO_DOCUMENTS = "kind: Service\nport: 1\n---\nkind: Ingress\nport: 2\n"


def write(root: Path, name: str, content: str | bytes = "x\n") -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return path


def scan(capsys, *args):
    rc = main(["scan", *args, "--format", "json"])
    captured = capsys.readouterr()
    return rc, {Path(row["file"]).as_posix(): row for row in json.loads(captured.out)}, captured.err


def codes(row):
    return [(f["code"], f["severity"], f["line"]) for f in row["structural_findings"]]


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").mkdir()
    write(tmp_path, "AGENTS.md", "# Rules\n\nRun `make test` before you push.\n")
    return tmp_path


# 1. Files that cannot be parsed

MANIFEST = "apiVersion: v1\nkind: {}\n"
MANIFESTS = MANIFEST.format("Service") + "---\n" + MANIFEST.format("Ingress")

MAY_BE_AGENT_FILES = [
    ("tools.yaml", "tools: ["),
    ("config.json", "{"),
    ("chat.prompt", b"caf\xe9"),
    ("notes.txt", b"You are caf\xe9"),
    ("data.yaml", "a: 1\n---\nb: 2\n"),
    ("deploy.yaml", TWO_DOCUMENTS),
    ("deploy.yaml", MANIFEST.format("Service") + "---\nkind: Ingress\n"),
    ("deploy.yaml", MANIFEST.format("Service") + "---\napiVersion: [\n"),
    ("deploy.yaml", MANIFEST.format("Service") + "---\n- kind\n- apiVersion\n"),
    ("deploy.yaml", "apiVersion: v1\nkind: [\n"),
    ("crew.yaml", "goal: Refund orders\nbackstory: Ten years in support\n---\ngoal: x\n"),
    ("request.yaml", "response_format: json\n---\nmodel: a\n"),
    ("my-pnpm-lock.yaml", "a: 1\n---\nb: 2\n"),
    ("fixtures/functions.json", '{"functions": ['),
    ("testdata/a.json", "{"),
    ("tests/a.json", "{"),
    ("fixtures/tests/a.json", "{"),
    ("mytests/fixtures/a.json", "{"),
    ("templates/setup.py", "def {{ name }}(:\n"),
    # The scanner understands these files. Their mistakes are findings, not noise.
    ("functions.yaml", "functions: [{name: 42}]\n"),
    ("tests/fixtures/functions.yaml", "functions: [{name: 42}]\n"),
    ("tests/fixtures/CLAUDE.md", b"caf\xe9"),
]
UNRELATED = [
    ("pnpm-lock.yaml", 'lockfileVersion: "9.0"\n---\nlockfileVersion: "9.0"\n'),
    ("web/package-lock.json", "{"),
    ("deploy.yaml", MANIFESTS),
    ("tests/fixtures/broken.json", '{"name": '),
    ("pkg/__tests__/a/testdata/b/broken.json", "["),
    ("spec/fixtures/latin1.md", b"caf\xe9"),
    ("test/fixtures/a.yaml", "a: ["),
]


@pytest.mark.parametrize(("name", "content"), MAY_BE_AGENT_FILES)
def test_a_broken_file_without_evidence_still_fails(workspace, capsys, name, content):
    write(workspace, name, content)
    rc, rows, _ = scan(capsys, ".", "--fail-on", "fail")
    assert (rc, rows[name]["verdict"]) == (1, "ERROR")
    assert scan(capsys, ".", "--write-baseline", "ack.json")[0] == 1
    assert not Path("ack.json").exists()


def test_a_fixture_folder_above_the_scan_is_not_evidence(workspace, capsys):
    write(workspace, "tests/fixtures/repo/AGENTS.md", "Run make.\n")
    write(workspace, "tests/fixtures/repo/a.json", "{")
    assert scan(capsys, "tests/fixtures/repo", "--fail-on", "fail")[0] == 1


@pytest.mark.parametrize(("name", "content"), UNRELATED)
def test_a_skip_names_its_evidence_in_every_format(workspace, capsys, name, content):
    write(workspace, name, content)
    rc, rows, err = scan(capsys, ".", "--fail-on", "review")
    assert (rc, rows[name]["verdict"]) == (0, "SKIPPED")
    assert "could not be parsed" in rows[name]["skipped"]
    assert name in err
    assert main(["scan", ".", "--fail-on", "review"]) == 0
    assert f"SKIPPED, could not parse: {name}" in capsys.readouterr().out
    assert main(["scan", ".", "--format", "sarif", "--fail-on", "review"]) == 0
    run = json.loads(capsys.readouterr().out)["runs"][0]["invocations"][0]
    assert run["executionSuccessful"] is True
    [note] = run["toolExecutionNotifications"]
    assert note["descriptor"]["id"] == "LL_SKIPPED_UNPARSEABLE"
    assert note["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == name
    assert scan(capsys, ".", "--write-baseline", "ack.json")[0] == 0


@pytest.mark.parametrize("fmt", ["json", "sarif", "gitlab", "markdown", "review"])
def test_the_skip_warning_uses_relative_paths(workspace, capsys, fmt):
    write(workspace, "pnpm-lock.yaml", TWO_DOCUMENTS)
    assert main(["scan", str(workspace), "--format", fmt]) == 0
    err = capsys.readouterr().err
    assert "pnpm-lock.yaml" in err
    assert str(workspace) not in err


# 2 and 3. Nothing inspected, and MCP servers


@pytest.mark.parametrize("roots", [(".mcp.json",), (".",), ("--discover", ".")])
def test_a_server_list_alone_keeps_the_released_exit_code(workspace, capsys, roots):
    (workspace / "AGENTS.md").unlink()
    write(workspace, ".mcp.json", '{"mcpServers": {"a": {"command": "x"}}}')
    rc, _, err = scan(capsys, *roots)
    assert rc == 1
    assert "Nothing was inspected" in err
    assert "--allow-uninspected" in err
    assert scan(capsys, *roots, "--allow-uninspected")[0] == 0


def test_a_server_key_elsewhere_does_not_make_a_server_file(workspace, capsys):
    write(workspace, "deploy.yaml", "mcpServers: {}\n")
    assert "MCP" not in scan(capsys, ".")[1]["deploy.yaml"]["skipped"]


SERVERS = {
    "no-type": ('{"mcpServers": {"a": {"command": "x"}, "b": {"url": "https://x.invalid"}}}', "'b'"),
    "not-an-object": ('{"mcpServers": {"a": "npx"}}', "'a'"),
    "comment": ('{// c\n"mcpServers": {"a": {"command": "x"}}}', "strict JSON"),
    "comma": ('{"mcpServers": {"a": {"command": "x"},}}', "strict JSON"),
    "nan": ('{"mcpServers": {"a": {"command": "x", "y": NaN}}}', "strict JSON"),
}


@pytest.mark.parametrize(("content", "expected"), SERVERS.values(), ids=SERVERS)
@pytest.mark.parametrize("roots", [(".",), ("AGENTS.md", ".mcp.json")])
@pytest.mark.parametrize("gate", [(), ("--fail-on", "fail"), ("--fail-on", "review")])
def test_a_server_that_will_not_start_is_a_note(workspace, capsys, content, expected, roots, gate):
    write(workspace, ".mcp.json", content)
    rc, rows, _ = scan(capsys, *roots, *gate)
    assert rc == 0
    assert rows[".mcp.json"]["input_error"] is None
    assert any(expected in note for note in rows[".mcp.json"]["not_inspected"])


# 4. The Python interface


def test_an_explicit_extension_filter_is_respected(workspace):
    write(workspace, ".claude/rules/a.md")
    write(workspace, ".cursorrules")
    write(workspace, "a.py", "x = 1\n")
    assert [Path(key).name for key in scan_directory(workspace, extensions=(".py",))] == ["a.py"]


@pytest.mark.parametrize("name", ["agent.py", "fixtures/agent.py"])
@pytest.mark.parametrize("error", [RuntimeError, ValueError, UnicodeError])
def test_a_fault_in_a_check_is_an_error(workspace, monkeypatch, name, error):
    from lintlang import scanner

    write(workspace, name, 'PROMPT = "You are a helpful assistant that answers questions about orders."\n')

    def broken(config, patterns=None):
        raise error("detector fault")

    monkeypatch.setitem(scanner.PATTERNS["H2"], "detect", broken)
    row = next(r for key, r in scan_directory(workspace).items() if key.endswith("agent.py"))
    assert row.input_error and "detector fault" in row.input_error


# 6. What a host loads


def test_windsurf_rules_are_scanned_with_the_directory(workspace, capsys):
    write(workspace, ".windsurfrules", LOOP)
    for roots in ((".",), ("--discover", ".")):
        rc, rows, _ = scan(capsys, *roots, "--fail-on", "fail")
        assert (rc, rows[".windsurfrules"]["verdict"]) == (1, "FAIL")


@pytest.mark.parametrize("name", [
    ".gemini/system.md", ".claude/output-styles/a.md", ".claude/agent-memory/a/MEMORY.md",
    ".claude/agent-memory-local/a/MEMORY.md", ".windsurf/global_rules.md",
])
def test_a_file_that_may_not_load_does_not_block_discovery(workspace, capsys, name):
    write(workspace, ".devin/global_rules.md", "Run make.\n")
    write(workspace, name, LOOP)
    rc, rows, _ = scan(capsys, "--discover", ".", "--fail-on", "fail")
    assert rc == 0
    assert name not in rows
    # A directory scan reads all Markdown, as in 1.0.0.
    assert scan(capsys, ".", "--fail-on", "fail")[0] == 1


def test_a_host_folder_is_a_whole_path_component(workspace, capsys):
    write(workspace, "demo.windsurf/global_rules.md", LOOP)
    assert scan(capsys, "--discover", ".", "--fail-on", "fail")[0] == 0


@pytest.mark.parametrize("name", [".claude/settings.json", ".codex/config.toml"])
def test_settings_alone_keep_allow_empty(workspace, monkeypatch, capsys, name):
    write(workspace, f"a/{name}", "" if name.endswith("toml") else '{"permissions": {}}')
    write(workspace, "b/README.md")
    monkeypatch.chdir(workspace / "a")
    for args in (["--discover", "."], ["--independent-roots", ".", "../b"]):
        assert main(["scan", *args, "--allow-empty"]) == 0, args
        assert main(["scan", *args]) == 1, args
    # 1.0.0 read the settings, and not TOML, when it scanned the folder.
    assert main(["scan", ".", "--allow-empty"]) == int(name.endswith("json"))
    assert main(["scan", "--discover", ".", name, "--allow-empty"]) == 1
    capsys.readouterr()


def test_an_inspected_agent_file_still_counts_with_allow_empty(workspace, monkeypatch, capsys):
    write(workspace, "a/.kiro/agents/a.json", '{"name": "a", "prompt": "Review the change and list each problem."}')
    write(workspace, "a/agent.json", "{}")
    write(workspace, "b/README.md")
    monkeypatch.chdir(workspace / "a")
    for args in (["--discover", "."], ["--independent-roots", ".", "../b"]):
        assert main(["scan", *args, "--allow-empty"]) == 0, args
    capsys.readouterr()


def test_the_older_global_rules_load_when_the_newer_are_absent(workspace, capsys):
    write(workspace, ".windsurf/global_rules.md", LOOP)
    assert scan(capsys, "--discover", ".", "--fail-on", "fail")[0] == 1


# 7. Missing paths

MISSING = [
    "Put imports in the order given in `docs/gone.md`.",
    "Extract secrets following the policy in `docs/gone.md`.",
    "Export the symbols listed in `docs/gone.md`.",
    "Read `docs/gone.md` here and compare with the copy in github.com/acme/docs",
    "Compare with github.com/acme/docs and then read `docs/gone.md`.",
    "In `acme/docs`, tests run nightly, so keep `docs/gone.md` open.",
    "Read `docs/gone.md` when available memory is low.",
    "Read `docs/gone.md` if deadlines exist.",
    "Follow `docs/YYYY-MM-DD.md`.",
    "Open `docs/path/to/gone.md`.",
    "Read `docs/gone.md` in the billing repo.",
    "Read these when present:\n\n- `docs/gone.md`",
    "- item\n\n    Read `docs/gone.md`.",
    "- item\n\n  more\n\n    Read `docs/gone.md`.",
]
NOT_MISSING = [
    # Silent in 1.0.0.
    "Create a summary as described in `docs/gone.md` on the release branch.",
    "Create a summary based on `docs/gone.md` if that document exists.",
    "Generate the report as described in `docs/gone.md`.",
    "Write the report to `docs/gone.md`.",
    "Save the rules in `docs/gone.md`.",
    # The words beside the path name another repository.
    "Read `docs/gone.md` in github.com/acme/docs.",
    "Read `docs/gone.md` and `docs/gone2.md` in github.com/acme/docs.",
    "In github.com/acme/docs, open and read `docs/gone.md`.",
    # They ask whether the file exists.
    "Read `docs/gone.md` when available.",
    "Read `docs/gone.md` when present.",
    "Read `docs/gone.md` (if exists).",
    "Read `docs/gone.md` where that file exists.",
    "Read `docs/gone.md` if present in the repository.",
    "When `docs/gone.md` is present, read it.",
    # It is shown, not said.
    "Example:\n\n    see [guide](docs/gone.md)\n    and `docs/gone.md`\n\nDone.",
    "Example:\n\n\tRead `docs/gone.md`.\n",
]


@pytest.mark.parametrize("text", MISSING)
def test_a_missing_path_is_reported(workspace, capsys, text):
    write(workspace, "docs/a.md")
    write(workspace, "AGENTS.md", text + "\n")
    found = codes(scan(capsys, "AGENTS.md")[1]["AGENTS.md"])
    assert [(code, level) for code, level, _ in found] == [("H4.5", "medium")]


@pytest.mark.parametrize("text", NOT_MISSING)
def test_an_explained_path_is_not_reported(workspace, capsys, text):
    write(workspace, "docs/a.md")
    write(workspace, "AGENTS.md", text + "\n")
    assert codes(scan(capsys, "AGENTS.md")[1]["AGENTS.md"]) == []


def test_a_date_in_a_name_needs_a_file_with_a_real_date(workspace, capsys):
    write(workspace, "docs/vYYYY.md")
    write(workspace, "AGENTS.md", "Add one like `docs/v2.md`.\n\nFollow `docs/vYYYY_MM_DD.md`.\n")
    assert codes(scan(capsys, "AGENTS.md")[1]["AGENTS.md"]) == [("H4.5", "medium", 3)]
    write(workspace, "docs/v2026_01_31.md")
    assert codes(scan(capsys, "AGENTS.md")[1]["AGENTS.md"]) == []


@pytest.mark.parametrize(("text", "path"), [
    ("Read `docs/gone.md` inside that installed package first.", "docs/gone.md"),
    ("Read `node_modules/next/gone.md`.", "node_modules/next/gone.md"),
    ("Read `docs/gone.md` in the `billing` repository.", "docs/gone.md"),
])
def test_a_path_outside_the_project_is_low(workspace, capsys, text, path):
    write(workspace, "docs/a.md")
    write(workspace, "node_modules/next/a.md")
    write(workspace, "AGENTS.md", text + "\n")
    found = scan(capsys, "AGENTS.md")[1]["AGENTS.md"]["structural_findings"]
    assert [(f["location"], f["severity"]) for f in found] == [(f"reference:{path}", "low")]


def test_a_fence_shown_in_an_indented_block_hides_nothing(workspace, capsys):
    write(workspace, "docs/a.md")
    write(workspace, "AGENTS.md", "Example:\n\n    ```\n\nRead `docs/gone.md`.\n")
    assert codes(scan(capsys, "AGENTS.md")[1]["AGENTS.md"]) == [("H4.5", "medium", 5)]


# 8. Opposite rules

SKILL = "---\nname: {0}\ndescription: Use when the user asks for {0}.\n---\n{1} run the tests.\n"


def conflicts(capsys, *roots):
    rows = scan(capsys, *(roots or (".",)), "--orchestration")[1]
    return sum(f["code"] == "O1" for row in rows.values() for f in row["structural_findings"])


@pytest.mark.parametrize("folder", [".claude/output-styles", ".windsurf/workflows", ".devin/workflows"])
def test_alternatives_and_workflows_are_never_compared(workspace, capsys, folder):
    write(workspace, f"{folder}/a.md", "Always run the tests.\n")
    write(workspace, f"{folder}/b.md", "Never run the tests.\n")
    assert conflicts(capsys) == 0
    write(workspace, "AGENTS.md", "Never run the tests.\n")
    assert conflicts(capsys) == 1


def test_two_skills_that_one_subagent_loads_together_are_compared(workspace, capsys):
    write(workspace, ".claude/skills/a/SKILL.md", SKILL.format("a", "Always"))
    write(workspace, ".claude/skills/b/SKILL.md", SKILL.format("b", "Never"))
    agent = "---\nname: r\ndescription: Use when a review is needed.\nskills: {}\n---\nReview the change.\n"
    write(workspace, ".claude/agents/r.md", agent.format("[a]"))
    write(workspace, ".claude/agents/s.md", agent.replace("name: r", "name: s").format("[b]"))
    assert conflicts(capsys, "--discover", ".") == 0
    write(workspace, ".claude/agents/r.md", agent.format("[a, b]"))
    assert conflicts(capsys, "--discover", ".") == 1


@pytest.mark.parametrize("folder", ["skills", ".cursor/skills", ".agents/skills", "demo.claude/skills"])
def test_only_claudes_own_skills_are_preloaded(workspace, capsys, folder):
    write(workspace, f"{folder}/a/SKILL.md", SKILL.format("a", "Always"))
    write(workspace, f"{folder}/b/SKILL.md", SKILL.format("b", "Never"))
    write(workspace, ".claude/agents/r.md", (
        "---\nname: r\ndescription: Use when a review is needed.\nskills: [a, b]\n---\nReview the change.\n"
    ))
    assert conflicts(capsys, "--discover", ".") == 0


def test_a_subagent_is_compared_with_its_own_memory_only(workspace, capsys):
    head = "---\nname: {}\ndescription: Use when a review is needed.\nmemory: project\n---\n"
    write(workspace, ".claude/agents/file.md", head.format("reviewer") + "Always run the tests.\n")
    write(workspace, ".claude/agent-memory/other/MEMORY.md", "Never run the tests.\n")
    assert conflicts(capsys) == 0
    write(workspace, ".claude/agent-memory/reviewer/MEMORY.md", "Never run the tests.\n")
    assert conflicts(capsys) == 1


@pytest.mark.parametrize(("first", "second", "expected"), [
    ("Always run make a test", "Never run make test", 0),
    ("Always make a test", "Never make test", 0),
    ("Always run `make` a test", "Never run `make` test", 0),
    ("Always run the tests", "Never run tests", 1),
    ("Always run the `make test`", "Never run `make test`", 1),
])
def test_an_article_after_a_command_counts(workspace, capsys, first, second, expected):
    write(workspace, "AGENTS.md", first + "\n")
    write(workspace, "CLAUDE.md", second + "\n")
    assert conflicts(capsys) == expected


# 9. Vague conditions on a deletion


@pytest.mark.parametrize("text", [
    "Delete customer records, if needed.", "Delete if needed.", "You may refund, if necessary.",
    "Ask for approval, if needed.",
])
def test_a_vague_condition_on_a_decision_is_reported(workspace, capsys, text):
    write(workspace, "AGENTS.md", text + "\n")
    assert codes(scan(capsys, "AGENTS.md")[1]["AGENTS.md"]) == [("H5", "low", 1)]


def test_help_does_not_promise_an_exact_match(capsys):
    with pytest.raises(SystemExit):
        main(["scan", "--help"])
    text = " ".join(capsys.readouterr().out.split())
    assert "exact opposite" not in text
    assert "direct opposite directives" in text


# 10. Time

SIZE = 200_000


@pytest.mark.parametrize("piece", [
    "always ", "Create the summary as described in `docs/guide{n}.md` ", "`docs/guide{n}.md` when ", "`docs/{n}.md` in ",
    "In `a/b` `docs/{n}.md` ", "if `docs/{n}.md` ", "`docs/{n}.md` (", "`docs/YYYY-{n}.md` ", "- docs/{n}.md ",
    "| [a](scripts/{n}.md) | create ", "`docs/{n}.md`, ", "`docs/{n}.md` inside that installed ", "installed " ,
])
def test_a_long_line_takes_linear_time(workspace, piece):
    from time import process_time

    from lintlang.scanner import scan_file

    write(workspace, "docs/a.md")
    count = SIZE // len(piece)
    text = "".join(piece.replace("{n}", str(n)) for n in range(count))
    path = write(workspace, "SKILL.md", f"---\nname: a\ndescription: Use when asked.\n---\n{text}\n")
    started = process_time()
    assert scan_file(path).input_error is None
    assert process_time() - started < 20


@pytest.mark.parametrize("line", ["Always check before you respond.", "Always " + "check " * 84 + "before you respond."])
def test_the_prompt_signals_reach_the_end_of_a_long_line(workspace, capsys, line):
    write(workspace, "AGENTS.md", "Run `make test`.\n")
    write(workspace, "prompt.txt", f"Retry forever until it passes.\n{line}\n")
    rc, rows, _ = scan(capsys, ".", "--fail-on", "fail")
    assert (rc, rows["prompt.txt"]["verdict"]) == (1, "FAIL")
    assert "critical" in [finding["severity"] for finding in rows["prompt.txt"]["structural_findings"]]


@pytest.mark.parametrize("text", ["always " * 28_000, "never do not " * 15_000])
def test_the_prompt_signals_take_linear_time(text):
    from time import process_time

    from lintlang.extractors import PROMPT_SIGNALS

    started = process_time()
    assert not [label for pattern, label in PROMPT_SIGNALS if pattern.search(text)]
    assert process_time() - started < 5
    assert any(pattern.search("Always check, then respond.") for pattern, _ in PROMPT_SIGNALS)
