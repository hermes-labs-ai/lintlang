"""O1 reports two rules only when both can apply to the same files."""

import json
from pathlib import Path

import pytest

from lintlang.cli import main
from lintlang.orchestration import detect_cross_file_conflicts
from lintlang.scanner import scan_file

RUN = "Always run the tests.\n"
SKIP = "Never run tests.\n"
SKILL = "---\nname: {0}\ndescription: Use when the user asks for {0}.\n---\n"


def count(tmp_path, files):
    results = {}
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        results[str(path)] = scan_file(path)
        assert results[str(path)].input_error is None
    findings, errors = detect_cross_file_conflicts(results)
    assert errors == []
    return len(findings)


def rule(key, value, extra=""):
    return f"---\n{key}: {value}\n{extra}---\n"


@pytest.mark.parametrize(("first", "second"), [
    ("AGENTS.md", "CLAUDE.md"),
    ("AGENTS.md", "apps/web/AGENTS.md"),
    ("CLAUDE.md", "apps/web/.claude/CLAUDE.md"),
    ("apps/web/AGENTS.md", ".github/copilot-instructions.md"),
    ("apps/web/AGENTS.md", ".claude/rules/testing.md"),
    ("apps/web/AGENTS.md", ".cursor/rules/testing.mdc"),
    ("apps/web/AGENTS.md", ".kiro/steering/testing.md"),
    ("AGENTS.md", ".claude/agents/reviewer.md"),
    ("apps/web/AGENTS.md", ".cursor/commands/fix.md"),
    ("apps/web/AGENTS.md", ".gemini/GEMINI.md"),
    ("apps/web/AGENTS.md", ".junie/guidelines.md"),
    ("apps/web/AGENTS.md", ".claude/AGENTS.md"),
    # The folder of these says nothing: another file can import them.
    ("docs/testing.md", "policies/ci.md"),
    ("docs/testing.md", "apps/web/AGENTS.md"),
    (".github/testing.md", "apps/web/AGENTS.md"),
    ("skills/a/SKILL.md", "apps/web/AGENTS.md"),
    ("skills/a/SKILL.md", "skills/a/references/x.md"),
])
def test_rules_with_overlapping_folders_conflict(tmp_path, first, second):
    assert count(tmp_path, {first: RUN, second: SKIP}) == 1


@pytest.mark.parametrize(("first", "second"), [
    ("apps/web/AGENTS.md", "apps/api/AGENTS.md"),
    ("apps/web/CLAUDE.md", "apps/web-admin/CLAUDE.md"),
    ("apps/web/.claude/CLAUDE.md", "apps/api/CLAUDE.md"),
    ("apps/web/.cursor/rules/a.mdc", "apps/api/.claude/rules/a.md"),
    (".github/workflows/AGENTS.md", "apps/web/AGENTS.md"),
    ("skills/a/references/x.md", "skills/b/SKILL.md"),
    # Codex reads the override instead of the file beside it.
    ("AGENTS.md", "AGENTS.override.md"),
])
def test_rules_for_separate_folders_do_not_conflict(tmp_path, first, second):
    for skill in ("a", "b") if first.startswith("skills/") else ():
        path = tmp_path / "skills" / skill / "SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_text(SKILL.format(skill), encoding="utf-8")
    assert count(tmp_path, {first: RUN, second: SKIP}) == 0


@pytest.mark.parametrize(("first", "second", "expected"), [
    ('["**/*.ts"]', '["**/*.py"]', 0),
    ('["src/**/*.ts"]', '["**/*.ts"]', 1),
    ('["src/**"]', '["tests/**"]', 0),
    ('["src/**"]', '["src/api/**/*.ts"]', 1),
    ('"src/**/*.{ts,tsx}"', '"**/*.tsx"', 1),
    ('"src/**/*.{ts,tsx}"', '"**/*.js"', 0),
    ('"**/*.ts, **/*.py"', '"lib/*.py"', 1),
    ('"*.ts"', '"src/api/handler.ts"', 1),
    ('"/src"', '"src/api/handler.ts"', 1),
    ('"**/test_*.py"', '"**/*_test.py"', 1),
    ('"src/[ab]/*.ts"', '"src/[cd]/*.ts"', 0),
    ('"src/[ab]/*.ts"', '"src/[bc]/*.ts"', 1),
    ('"src/[a-f]/*.ts"', '"src/[g-z]/*.ts"', 0),
    ('"src/[a-f]/*.ts"', '"src/[f-z]/*.ts"', 1),
    ('"src/[a-f]/*.ts"', '"src/b/*.ts"', 1),
    ('"src/[!a-f]/*.ts"', '"src/b/*.ts"', 0),
    ('"src/[^a-f]/*.ts"', '"src/[a-g]/*.ts"', 1),
    ('"src/[!a]/*.ts"', '"src/[!b]/*.ts"', 1),
    ('"src/[]a]/*.ts"', '"src/a/*.ts"', 1),
    ('"src/[a-]/*.ts"', '"src/-/*.ts"', 1),
    # The meaning of these names is unclear, so each counts as every name.
    ('"src/[[:alpha:]]/*.ts"', '"src/a/*.ts"', 1),
    ('"src/[ab/*.ts"', '"src/a/*.ts"', 1),
    ("'src/\\[a]/*.ts'", '"src/a/*.ts"', 1),
    ("'app/\\[id\\]/page.tsx'", "'app/\\[id\\]/page.tsx'", 1),
    ("'app/\\[id\\]/**'", "'app/\\[id\\]/page.tsx'", 1),
    ("'app/\\[id\\]/page.tsx'", "'app/*/page.tsx'", 1),
    ("'app/\\[id\\]/page.tsx'", "'web/\\[id\\]/page.tsx'", 0),
    ('"src/*"', '"src/api/**"', 0),
    ('"src/*"', '"src/api"', 1),
    ('"**/test_?.py"', '"**/test_ab.py"', 0),
])
def test_path_scoped_rules_conflict_only_when_paths_overlap(tmp_path, first, second, expected):
    files = {".claude/rules/a.md": rule("paths", first) + RUN, ".claude/rules/b.md": rule("paths", second) + SKIP}
    assert count(tmp_path, files) == expected


@pytest.mark.parametrize(("first", "second", "expected"), [
    ("*.ts", "*.py", 0),
    ("**/*.ts, **/*.tsx", "**/*.py", 0),
    ("*.{ts,tsx}", "*.tsx", 1),
])
def test_unquoted_cursor_globs_keep_their_scope(tmp_path, first, second, expected):
    files = {
        ".cursor/rules/a.mdc": rule("globs", first, "alwaysApply: false\n") + RUN,
        ".cursor/rules/b.mdc": rule("globs", second, "alwaysApply: false\n") + SKIP,
    }
    assert count(tmp_path, files) == expected


@pytest.mark.parametrize(("name", "header"), [
    (".claude/rules/a.md", rule("paths", '["apps/web/**"]')),
    (".cursor/rules/a.mdc", rule("globs", "apps/web/**/*.ts", "alwaysApply: false\n")),
    (".cursor/rules/a.mdc", rule("globs", "**/*.py,apps/web/*.ts", "alwaysApply: false\n")),
    (".github/instructions/a.instructions.md", rule("applyTo", '"apps/web/**"')),
    (".kiro/steering/a.md", rule("inclusion", "fileMatch", "fileMatchPattern: 'apps/web/**'\n")),
    (".windsurf/rules/a.md", rule("trigger", "glob", "globs: apps/web/**\n")),
])
def test_each_host_scope_is_compared_with_nested_instructions(tmp_path, name, header):
    assert count(tmp_path / "in", {name: header + RUN, "apps/web/AGENTS.md": SKIP}) == 1
    if "**/*.py" not in header:  # That one also covers the Python files in apps/api.
        assert count(tmp_path / "out", {name: header + RUN, "apps/api/AGENTS.md": SKIP}) == 0
    assert count(tmp_path / "root", {name: header + RUN, "AGENTS.md": SKIP}) == 1


@pytest.mark.parametrize(("name", "header"), [
    (".cursor/rules/a.mdc", rule("globs", "apps/web/**", "alwaysApply: true\n")),
    (".claude/rules/a.md", "---\npaths: [apps/web]\nno key here\n---\n"),
    (".claude/rules/a.md", rule("paths", "[]")),
    (".claude/rules/a.md", rule("paths", '"!apps/api/**"')),
    (".kiro/steering/a.md", rule("inclusion", "always", "fileMatchPattern: 'apps/web/**'\n")),
])
def test_rules_the_host_does_not_scope_apply_everywhere(tmp_path, name, header):
    assert count(tmp_path, {name: header + RUN, "apps/api/AGENTS.md": SKIP}) == 1


@pytest.mark.parametrize(("first", "second"), [
    (".claude/skills/a/SKILL.md", ".claude/skills/b/SKILL.md"),
    (".claude/agents/a.md", ".claude/agents/b.md"),
    (".claude/agents/a.md", ".claude/commands/b.md"),
    (".github/agents/a.agent.md", ".github/agents/b.agent.md"),
])
def test_units_loaded_for_separate_tasks_do_not_conflict(tmp_path, first, second):
    files = {first: SKILL.format("a") + RUN, second: SKILL.format("b") + SKIP}
    assert count(tmp_path, files) == 0
    assert count(tmp_path / "with-root", {**files, "AGENTS.md": SKIP}) == 1


def test_a_skill_conflicts_with_its_own_reference(tmp_path):
    assert count(tmp_path, {
        ".claude/skills/a/SKILL.md": SKILL.format("a") + RUN, ".claude/skills/a/references/ci.md": SKIP,
    }) == 1


def test_scope_does_not_depend_on_how_the_scan_is_started(tmp_path, monkeypatch, capsys):
    for name, text in {"apps/web/AGENTS.md": RUN, "apps/api/AGENTS.md": SKIP, "AGENTS.md": "Be on time.\n"}.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    monkeypatch.chdir(tmp_path / "apps")
    for target in (["--discover", "."], ["."], ["web/AGENTS.md", str(tmp_path / "apps/api/AGENTS.md")]):
        assert main(["scan", *target, "--orchestration", "--fail-on", "review", "--format", "json"]) == 0
        json.loads(capsys.readouterr().out)
    (tmp_path / "apps" / "CLAUDE.md").write_text(SKIP, encoding="utf-8")
    assert main(["scan", "--discover", ".", "--orchestration", "--fail-on", "review", "--format", "json"]) == 1


def test_sample_reports_the_nested_rule_and_not_the_sibling_one(capsys):
    fixture = Path(__file__).resolve().parents[1] / "samples" / "fixtures" / "folder-conflicts"
    assert main(["scan", "--discover", str(fixture), "--orchestration", "--fail-on", "review", "--format", "json"]) == 1
    rows = json.loads(capsys.readouterr().out)
    (finding,) = [f for row in rows for f in row["structural_findings"]]
    assert finding["code"] == "O1"
    assert finding["evidence"] == "**Always** run the tests. | - Never run `tests`."


def test_a_linked_rule_keeps_the_scope_of_the_place_it_is_loaded_from(tmp_path):
    shared = tmp_path / "shared" / "testing.md"
    shared.parent.mkdir()
    shared.write_text(RUN, encoding="utf-8")
    link = tmp_path / ".claude" / "rules" / "testing.md"
    link.parent.mkdir(parents=True)
    try:
        link.symlink_to(shared)
    except OSError:
        pytest.skip("requires symlinks")
    nested = tmp_path / "apps" / "web" / "AGENTS.md"
    nested.parent.mkdir(parents=True)
    nested.write_text(SKIP, encoding="utf-8")
    for paths, expected in (((link, nested), 1), ((shared, link, nested), 1), ((shared, nested), 1)):
        findings, errors = detect_cross_file_conflicts({str(p): scan_file(p) for p in paths})
        assert errors == []
        assert len(findings) == expected


@pytest.mark.parametrize("checkout", ["repo", ".codex/worktrees/1/repo", "main/.claude/worktrees/fix"])
def test_folders_above_the_checkout_do_not_change_the_scope(tmp_path, checkout):
    root = tmp_path / checkout
    (root / ".git").mkdir(parents=True)
    assert count(root, {"AGENTS.md": RUN, "AGENTS.override.md": SKIP}) == 0
    assert count(root, {".claude/rules/a.md": rule("paths", '["web/**"]') + RUN, "web/AGENTS.md": SKIP}) == 1


def test_a_checkout_inside_a_rules_or_skills_folder_applies_to_the_project_around_it(tmp_path):
    for nested in ("", ".claude/rules/shared", ".claude/skills/review"):
        (tmp_path / nested / ".git").mkdir(parents=True)
    assert count(tmp_path, {".claude/rules/shared/r.md": RUN, "apps/web/AGENTS.md": SKIP}) == 1
    agent = "---\nname: a\ndescription: Reviews code changes.\nskills: review\n---\n"
    skill = "---\nname: review\ndescription: Use when asked for a review.\n---\n"
    assert count(tmp_path, {".claude/agents/a.md": agent + RUN, ".claude/skills/review/SKILL.md": skill + SKIP}) == 1


def test_direct_files_do_not_overlap_a_nested_folder(tmp_path):
    assert count(tmp_path, {".claude/rules/a.md": rule("paths", '["src/*"]') + RUN, "src/api/AGENTS.md": SKIP}) == 0


@pytest.mark.parametrize("paths", ["{,}" * 40, "{a,b}" * 3000, "{a,b}/" * 40, "a/" * 1500])
def test_a_huge_pattern_counts_as_every_file(tmp_path, paths):
    assert count(tmp_path, {".claude/rules/a.md": rule("paths", f'"{paths}"') + RUN, "web/AGENTS.md": SKIP}) == 1


@pytest.mark.parametrize("skills", ["[b]", "[a, b]", "a, b", "\n  - b"])
def test_a_preloaded_skill_is_compared_with_its_subagent(tmp_path, skills):
    header = f"---\nname: reviewer\ndescription: Use when reviewing.\nskills: {skills}\n---\n"
    files = {".claude/agents/team/reviewer.md": header + RUN, ".claude/skills/b/SKILL.md": SKILL.format("b") + SKIP}
    assert count(tmp_path, files) == 1


@pytest.mark.parametrize("header", ["", "skills: [bb]\n", "skills: 3\n"])
def test_a_skill_the_subagent_does_not_preload_stays_separate(tmp_path, header):
    header = f"---\nname: reviewer\ndescription: Use when reviewing.\n{header}---\n"
    files = {".claude/agents/reviewer.md": header + RUN, ".claude/skills/b/SKILL.md": SKILL.format("b") + SKIP}
    assert count(tmp_path, files) == 0


def test_devin_reads_only_one_of_its_two_global_rules_files(tmp_path):
    files = {".devin/global_rules.md": RUN, ".windsurf/global_rules.md": SKIP}
    assert count(tmp_path, files) == 0
    assert count(tmp_path / "other", {"AGENTS.md": RUN, ".windsurf/global_rules.md": SKIP}) == 1
    assert count(tmp_path / "third", {"AGENTS.md": RUN, ".devin/global_rules.md": SKIP}) == 1
    nested = {".devin/global_rules.md": RUN, "web/.windsurf/global_rules.md": SKIP}
    assert count(tmp_path / "nested", nested) == 1


def test_devin_rules_keep_their_declared_paths(tmp_path):
    files = {".devin/rules/a.md": rule("globs", '"api/**"') + RUN, ".windsurf/rules/b.md": rule("globs", '"web/**"') + SKIP}
    assert count(tmp_path, files) == 0
    files[".windsurf/rules/b.md"] = rule("globs", '"api/v1/**"') + SKIP
    assert count(tmp_path, files) == 1


@pytest.mark.parametrize(("setting", "expected"), [("true", 0), ("false", 1)])
def test_a_skill_that_only_a_person_can_start_is_not_preloaded(tmp_path, setting, expected):
    header = "---\nname: reviewer\ndescription: Use when reviewing.\nskills: [b]\n---\n"
    skill = SKILL.format("b").replace("name: b\n", f"name: b\ndisable-model-invocation: {setting}\n")
    assert f"disable-model-invocation: {setting}" in skill
    assert count(tmp_path, {".claude/agents/reviewer.md": header + RUN, ".claude/skills/b/SKILL.md": skill + SKIP}) == expected


REVIEWER = "---\nname: reviewer\ndescription: Use when reviewing.\n{}skills: {}\n---\nReview changes.\n"


@pytest.mark.parametrize(("setting", "folder", "expected"), [
    ("memory: project\n", "agent-memory", 1),
    ("memory: local\n", "agent-memory-local", 1),
    ("memory: project\n", "agent-memory-local", 0),
    ("memory: local\n", "agent-memory", 0),
    # Its memory is in the home folder, not in this project.
    ("memory: user\n", "agent-memory", 0),
    ("memory: user\n", "agent-memory-local", 0),
    ("memory: true\n", "agent-memory", 0),
    ("", "agent-memory", 0),
    ("", "agent-memory-local", 0),
])
@pytest.mark.parametrize("skills", ["[b]", "[a, b]", "[b, a]"])
def test_a_memory_is_compared_with_preloaded_skills_only_if_both_load(tmp_path, setting, folder, expected, skills):
    files = {
        ".claude/agents/reviewer.md": REVIEWER.format(setting, skills),
        f".claude/{folder}/reviewer/MEMORY.md": SKIP,
        ".claude/skills/a/SKILL.md": SKILL.format("a") + "Read the plan.\n",
        ".claude/skills/b/SKILL.md": SKILL.format("b") + RUN,
    }
    assert count(tmp_path, files) == expected


@pytest.mark.parametrize("project", ["", "work/app/"])
@pytest.mark.parametrize(("setting", "expected"), [("user", 1), ("local", 0)])
def test_a_user_memory_is_the_one_in_the_home_folder(tmp_path, monkeypatch, project, setting, expected):
    for variable in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(variable, str(tmp_path))
    files = {
        f"{project}.claude/agents/reviewer.md": REVIEWER.format(f"memory: {setting}\n", "[b]"),
        ".claude/agent-memory/reviewer/MEMORY.md": SKIP,
        f"{project}.claude/skills/b/SKILL.md": SKILL.format("b") + RUN,
    }
    assert count(tmp_path, files) == expected


@pytest.mark.parametrize(("mode", "folder"), [("project", "agent-memory"), ("local", "agent-memory-local")])
def test_a_memory_is_not_compared_with_the_skill_of_another_subagent(tmp_path, mode, folder):
    files = {
        ".claude/agents/reviewer.md": REVIEWER.format(f"memory: {mode}\n", "[a]"),
        ".claude/agents/tester.md": REVIEWER.format(f"memory: {mode}\n", "[b]").replace("name: reviewer", "name: tester"),
        f".claude/{folder}/reviewer/MEMORY.md": SKIP,
        ".claude/skills/a/SKILL.md": SKILL.format("a") + "Read the plan.\n",
        ".claude/skills/b/SKILL.md": SKILL.format("b") + RUN,
    }
    assert count(tmp_path, files) == 0


def test_a_memory_belongs_to_the_subagent_of_its_own_project(tmp_path):
    files = {
        "web/.claude/agents/reviewer.md": REVIEWER.format("memory: project\n", "[a]"),
        "web/.claude/agent-memory/reviewer/MEMORY.md": SKIP,
        "web/.claude/skills/b/SKILL.md": SKILL.format("b") + RUN,
        "api/.claude/agents/reviewer.md": REVIEWER.format("memory: project\n", "[b]"),
    }
    assert count(tmp_path, files) == 0


@pytest.mark.parametrize("folder", [".kiro/prompts/{}.md", ".claude/agent-memory-local/{}/MEMORY.md"])
def test_prompts_and_local_memories_are_loaded_one_at_a_time(tmp_path, folder):
    assert count(tmp_path, {folder.format("a"): RUN, folder.format("b"): SKIP}) == 0


@pytest.mark.parametrize("files", [
    {"CLAUDE.md": "@a/CLAUDE.md\n@b/CLAUDE.md\n"},
    {"CLAUDE.md": "@docs/all.md\n", "docs/all.md": "@../a/CLAUDE.md and @../b/CLAUDE.md\n"},
    {"c/CLAUDE.md": "@../a/CLAUDE.md\n@../b/CLAUDE.md\n"},
])
def test_files_that_one_claude_md_imports_are_compared(tmp_path, files):
    assert count(tmp_path, {**files, "a/CLAUDE.md": RUN, "b/CLAUDE.md": SKIP}) == 1


def test_an_import_from_the_same_folder_does_not_join_sibling_folders(tmp_path):
    files = {f"{name}/CLAUDE.md": "@AGENTS.md\n" for name in "ab"}
    assert count(tmp_path, {**files, "a/AGENTS.md": RUN, "b/AGENTS.md": SKIP}) == 0
