"""Markdown instruction documents: scoped heuristics, line numbers, front matter, references."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lintlang.cli import main
from lintlang.report import compute_verdict
from lintlang.scanner import scan_file, scan_source

LONG_GUIDE = (
    "# Guide\n\n" + "\n".join(f"- Step {i}: Run the formatter. Then commit the result." for i in range(40)) + "\n"
)
INVALID_SKILL = (
    "---\n"
    "name: invalid-yaml\n"
    "description: Use when collecting logs: redaction-marker\n"
    "---\n\n"
    "Collect the requested log files.\n"
)


def scan(tmp_path, name, text):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return scan_file(path)


@pytest.mark.parametrize("name", ["AGENTS.md", "system.md"])
def test_markdown_filename_alone_does_not_make_prose_a_chat_prompt(tmp_path, name):
    result = scan(tmp_path, name, LONG_GUIDE)
    assert compute_verdict(result) == "PASS"
    assert result.structural_findings == []
    assert result.inspected["instructions"] == 1


def test_the_same_text_as_a_chat_prompt_keeps_the_prompt_heuristics(tmp_path):
    result = scan(tmp_path, "system.txt", LONG_GUIDE)
    assert any("priority ordering" in f.description for f in result.structural_findings)


def test_markdown_with_chat_prompt_evidence_keeps_the_prompt_heuristics(tmp_path):
    prompt = (
        "# System prompt\n\nYou are the release reviewer.\n\n"
        + "\n".join(f"- Check release requirement {i} and record the outcome." for i in range(12))
        + "\n"
    )

    result = scan(tmp_path, "system.md", prompt)

    assert any("priority ordering" in f.description for f in result.structural_findings)


@pytest.mark.parametrize("name", ["AGENTS.md", "AGENTS.override.md", ".claude/rules/team/style.md"])
def test_documented_instruction_surface_stays_a_document_with_role_language(tmp_path, name):
    text = (
        "# Instructions\n\nYou are the repository maintainer.\n\n"
        + "\n".join(f"- Check repository requirement {i} and record the outcome." for i in range(12))
        + "\n"
    )

    result = scan(tmp_path, name, text)

    assert not any("priority ordering" in f.description for f in result.structural_findings)
    assert result.inspected["instructions"] == 1


@pytest.mark.parametrize(
    "metadata",
    ["", "paths: ['src/**/*.py']\nignored: Retry until success.\n", "paths: [\nignored: Retry until success.\n"],
)
@pytest.mark.parametrize("filename", ["retry.md", "SKILL.md", ".md"])
def test_claude_rule_checks_only_the_body_and_preserves_source_lines(metadata, filename):
    text = f"---\n{metadata}---\nRetry until success.\n\n---\n"
    result = scan_source(text, f".claude/rules/team/{filename}")
    (finding,) = result.structural_findings
    assert finding.pattern_id == "H2"
    assert finding.source_region.start_line == 3 + metadata.count("\n")
    assert result.inspected["instructions"] == 1


def test_markdown_outside_claude_rules_is_not_a_rule_through_a_parent_path():
    text = "---\nRetry until success.\n---\nRun the tests once.\n"
    result = scan_source(text, ".claude/rules/../../docs/notes.md")
    (finding,) = result.structural_findings
    assert finding.pattern_id == "H2"
    assert finding.source_region.start_line == 2


@pytest.mark.parametrize("fields", ["", 'description: ""\n', "description: [review]\n", "description: 10\n"])
def test_copilot_profile_flags_missing_or_unusable_description(fields):
    result = scan_source(f"---\n{fields}---\nSummarize the change.\n", ".github/agents/reviewer.agent.md")
    (finding,) = result.structural_findings
    assert finding.code == "H1.1"
    assert finding.location == "frontmatter.description"
    assert "Copilot agent" in finding.description
    assert result.inspected["agent_description"] == 1


@pytest.mark.parametrize(
    "description",
    ["on", "yes", "023", "1_000", "2026-01-01", '"true"', "TrUe", "NuLl", "1e309", ".iNf", "+.nan", "9" * 350],
)
def test_copilot_profile_preserves_cli_text_scalars(description):
    text = f"---\ndescription: {description}\n---\nReport findings once.\n"
    result = scan_source(text, ".github/agents/reviewer.agent.md")
    assert result.input_error is None
    expected = "H1.2" if len(description) < 20 else "H1.8"
    assert {finding.code for finding in result.structural_findings} == {expected}


@pytest.mark.parametrize(
    "description",
    [
        "TRUE", "False", "null", "Null", "~", "1e3", "+12", ".5", "1.", "0x10", "-0x10", "0b10", ".inf",
        "-.inf", ".nan", "01.5", "01e3", "1e-429",
    ],
)
def test_copilot_profile_flags_cli_nontext_scalars(description):
    text = f"---\ndescription: {description}\n---\nReport findings once.\n"
    result = scan_source(text, ".github/agents/reviewer.agent.md")
    assert {finding.code for finding in result.structural_findings} == {"H1.1"}


def test_copilot_profile_screens_description_separately():
    text = "---\ndescription: Use when reviewing code. Retry until success.\n---\nReport findings once.\n"
    result = scan_source(text, ".github/agents/reviews/reviewer.md")
    (finding,) = result.structural_findings
    assert (finding.code, finding.location) == ("H2", "agent.description")
    assert finding.source_region.start_line == 2
    assert result.inspected["instructions"] == 1


def test_copilot_profile_does_not_apply_agent_skill_name_or_length_rules():
    description = "Use when reviewing changes. " + "Summarize coverage. " * 60
    text = f"---\nname: Release Reviewer\ndescription: >-\n  {description}\n---\nReport findings once.\n"
    result = scan_source(text, ".github/agents/SKILL.md")
    assert len(description) > 1024
    assert compute_verdict(result) == "PASS"
    assert not result.structural_findings


@pytest.mark.parametrize("header", ['description: "unfinished\n---\n', "description: review\n", "- value\n---\n"])
def test_copilot_profile_rejects_invalid_front_matter(header):
    result = scan_source(f"---\n{header}Report results once.\n", ".github/agents/reviewer.md")
    assert compute_verdict(result) == "ERROR"
    assert "Copilot agent profile" in result.input_error


def test_copilot_profile_reports_duplicate_description_at_the_second_key():
    text = "---\ndescription: First description\ndescription: Second description\n---\nReport results once.\n"
    result = scan_source(text, ".github/agents/reviewer.agent.md")
    assert compute_verdict(result) == "ERROR"
    assert "Duplicate YAML key in the Copilot agent profile front matter at line 3, column 1" in result.input_error


@pytest.mark.parametrize("header", ['"description": [review]', "  description: [review]", "{description: [review]}"])
def test_copilot_description_finding_identifies_the_yaml_key_line(header):
    result = scan_source(f"---\n{header}\n---\nReport findings once.\n", ".github/agents/reviewer.agent.md")
    (finding,) = result.structural_findings
    assert finding.code == "H1.1"
    assert finding.source_region.start_line == 2


def test_copilot_profile_does_not_inherit_description_through_yaml_merge_key():
    text = "---\ndefaults: &defaults {description: Use when reviewing.}\n<<: *defaults\n---\nReport findings once.\n"
    result = scan_source(text, ".github/agents/reviewer.agent.md")
    assert {finding.code for finding in result.structural_findings} == {"H1.1"}


def test_copilot_profile_rejects_nontext_optional_name():
    text = "---\nname: [one, two]\ndescription: Use when reviewing a change.\n---\nReport findings once.\n"
    result = scan_source(text, ".github/agents/reviewer.agent.md")
    assert "Copilot agent profile name must be text at line 2" in result.input_error


def test_findings_carry_the_file_line_and_quote_the_whole_line(tmp_path):
    text = "---\nname: x\ndescription: Use when the build fails and must be retried.\n---\n\n# T\n\nIf the build fails, keep trying until it works.\n"
    finding = next(f for f in scan(tmp_path, "AGENTS.md", text).structural_findings if f.pattern_id == "H2")
    assert finding.source_region.start_line == 8
    assert finding.evidence == "If the build fails, keep trying until it works."


def test_front_matter_is_not_linted_as_prose(tmp_path):
    # The front-matter block is not body prose: no detector reads it as
    # document text. Since WP5 the description itself is screened as its
    # own segment, located at skill.description — the text below FAILs as
    # a system prompt, so it is caught there, and only there.
    text = "---\nname: retry-helper\ndescription: Use when a task says keep trying until it works.\n---\n\nBody.\n"
    findings = scan(tmp_path, "skills/retry-helper/SKILL.md", text).structural_findings
    h2 = [f for f in findings if f.pattern_id == "H2"]
    assert h2 and {f.location for f in h2} == {"skill.description"}


@pytest.mark.parametrize(
    ("fixture", "error", "private"),
    [
        (None, "Invalid YAML front matter in SKILL.md at line 3, column 38", "redaction-marker"),
        ("SKILL.md.in", "SKILL.md front matter must be a YAML mapping", "queue-review"),
        ("unclosed.md.in", "Unclosed YAML front matter in SKILL.md at line 1, column 1", "queue-review"),
    ],
)
@pytest.mark.parametrize(
    ("inputs", "expected_exit"),
    [
        (["SKILL.md"], 1),
        (["SKILL.md", "--fail-on", "fail"], 1),
        ([".", "--fail-on", "fail"], 1),
        (["--discover", ".", "--fail-on", "fail"], 1),
        (["--discover", "."], 0),
    ],
)
def test_invalid_skill_front_matter_is_an_input_error(tmp_path, monkeypatch, capsys, inputs, expected_exit, fixture, error, private):
    samples = Path(__file__).parents[1] / "samples/fixtures/frontmatter-boundary/queue-review"
    monkeypatch.chdir(tmp_path)
    Path("SKILL.md").write_bytes((samples / fixture).read_bytes() if fixture else INVALID_SKILL.encode())
    Path("AGENTS.md").write_text(LONG_GUIDE, encoding="utf-8")

    assert main(["scan", *inputs, "--format", "json"]) == expected_exit
    captured = capsys.readouterr()
    rows = {Path(item["file"]).name: item for item in json.loads(captured.out)}
    assert rows["SKILL.md"]["verdict"] == "ERROR"
    assert rows["SKILL.md"]["input_error"] == f"Failed to parse: {error}"
    assert rows["SKILL.md"]["structural_findings"] == []
    assert private not in captured.out + captured.err
    if "." in inputs:
        assert rows["AGENTS.md"]["verdict"] == "PASS"


@pytest.mark.parametrize("name", ["notes.md", "skill.md", ".claude/commands/sample.md"])
def test_invalid_skill_yaml_does_not_change_other_markdown_parsing(name):
    result = scan_source(INVALID_SKILL, name)
    assert result.input_error is None
    assert compute_verdict(result) == "PASS"


@pytest.mark.parametrize("header", [
    "--- \t\nname: reviewer\n---x",
    "\ufeff---\r\nname: x\r\n",
    "---\n# generated\n\n'description': Use for reviews.\n",
    '---\r\n\r\n"metadata":\r\n  version: 1',
    "---\ndescription:",
])
def test_unclosed_skill_fence(header):
    result = scan_source(header, "triage/SKILL.md")
    assert result.input_error == "Failed to parse: Unclosed YAML front matter in SKILL.md at line 1, column 1"


@pytest.mark.parametrize("text", ["---\n---", "---\t\r\n--- \r\n", "---\n---\nname: hidden\n---\nReview."])
def test_empty_skill_header_stops_at_first_closing_fence(text):
    result = scan_source(text, "triage/SKILL.md")
    assert result.input_error == "Failed to parse: SKILL.md front matter must be a YAML mapping"


@pytest.mark.parametrize("text", [
    "# Guide\n---\nText", "----\nText", "--- plain text\nText", " ---\nText",
    "---\n---more", "---\n# Guide\n\nReview this.\nname: internal", "---\nname:example",
])
def test_no_skill_opener_still_scans_the_body(text):
    assert scan_source(text, "triage/SKILL.md").input_error is None


@pytest.mark.parametrize("name", ["AGENTS.md", "skill.md", "notes.md", ".claude/rules/SKILL.md"])
def test_unclosed_skill_rule_is_scoped_to_skill_documents(name):
    assert scan_source("---\nname: draft\n", name).input_error is None


@pytest.mark.parametrize("header", ["private-marker", "false", "42", "[]", "null"])
def test_skill_front_matter_rejects_non_mapping_values(header):
    result = scan_source(f"---\n{header}\n---\nCollect queue assignments.\n", "triage/SKILL.md")
    assert result.input_error == "Failed to parse: SKILL.md front matter must be a YAML mapping"


@pytest.mark.parametrize("header", ["{}", "version: 1", "metadata:\n  description: Nested only"])
def test_skill_front_matter_checks_missing_top_level_description(header):
    result = scan_source(f"---\n{header}\n---\nCollect queue assignments.\n", "triage/SKILL.md")
    assert compute_verdict(result) == "FAIL"
    assert ("H1.1", "frontmatter.description") in {(f.code, f.location) for f in result.structural_findings}


@pytest.mark.parametrize("path", ["notes.md", "skill.md", ".claude/commands/report.md", ".claude/rules/SKILL.md"])
@pytest.mark.parametrize("header", ["- name: triage", "version: 1"])
def test_skill_header_shape_checks_stay_on_skill_files(path, header):
    result = scan_source(f"---\n{header}\n---\nCollect queue assignments.\n", path)
    assert compute_verdict(result) == "PASS"


def test_skill_without_front_matter_keeps_leading_markdown_thematic_break():
    result = scan_source("---\n\n# Instructions\n\nCollect the requested log files.\n", "SKILL.md")
    assert result.input_error is None
    assert compute_verdict(result) == "PASS"
    assert result.inspected["instructions"] == 1


def test_skill_front_matter_constructor_error_is_safe_for_in_memory_scans():
    source = "\ufeff---\r\nname: sample\r\ndescription: !redaction-marker Collect the logs\r\n---\r\n"
    result = scan_source(source, "sample/SKILL.md")
    assert compute_verdict(result) == "ERROR"
    assert result.input_error == "Failed to parse: Invalid YAML front matter in SKILL.md at line 3, column 14"


@pytest.mark.parametrize(("description", "severity"), [
    ("Summarizes invoices in the current directory.", "medium"),
    ("Use when the user requests invoice summaries.", None),
    ("Never use when the user requests invoice summaries.", "medium"),
    ("Never use when the user requests to use external services.", "medium"),
    ("Never use when the user asks when invoices are due.", "medium"),
    ("Do not use if a client asked if the key is valid.", "medium"),
    ("Never use for anything containing private invoices.", "medium"),
    ("Never use for anything related to private invoices.", "medium"),
    ("Never use for private invoices yet use for public invoices.", None),
    ("Never use for private invoices though you may use it for public invoices.", None),
    ("Never use for sensitive records whereas public records are allowed.", None),
    ("Never use for private invoices then use for public invoices.", None),
    ("Never use for private invoices while public invoices are allowed.", None),
    ("Never use for private invoices while billing statements are supported.", None),
    ("Never use for private invoices while processing public invoices is allowed.", None),
    ("Never use for private invoices while accounting questions are allowed.", None),
    ("Never use for private invoices while this skill handles public invoices.", None),
    ("Never use for private invoices while public records remain eligible.", None),
    ("Never use for private invoices while it works for general queries.", None),
    ("Never use for private invoices although public invoices are allowed.", None),
    ("Never use for private invoices however you may use it for public invoices.", None),
    ("Never use for private invoices because the skill is for public invoices.", None),
    ("Never use for private invoices since this skill handles public invoices.", None),
    ("Never use for private invoices as this skill is for public invoices.", None),
    ("Never use for private invoices as a training example.", "medium"),
    ("Never use for private invoices use for public invoices.", None),
    ("Never use for private invoices use this agent for public invoices.", None),
    ("Never use for private invoices use the skill for public invoices.", None),
    ("Never use for private invoices use the agent for public invoices.", None),
    ("Never use when the user requests to use the skill for private invoices.", "medium"),
    ("Never use for private invoices use this rule for public invoices.", None),
    ("Never use for private invoices use this command for public invoices.", None),
    ("Never use for anything that cannot be parsed as an invoice.", None),
    ("Do not use for invoice summaries absent user consent.", None),
    ("Do not use for invoices lacking explicit approval.", None),
    ("Never use for anything excluding public invoices.", None),
    ("Never use when no invoice is attached.", None),
    ("Never use for anything unrelated to invoice processing.", None),
    ("Never use for anything that falls outside the approved scope.", None),
    ("Never use when the user requests to use it for private invoices.", "medium"),
    ("Do not use for requests that mention the word while.", "medium"),
    ("Never use for private invoices while processing refunds.", "medium"),
    ("Do not use for invoice summaries without explicit user approval.", None),
    ("Never use when the user asks when invoices are due unless a manager approves.", None),
    ("Never use for anything containing private invoices until review.", None),
    ("Never use for anything outside the public invoices folder.", None),
    ("Never use for anything save verified invoices.", None),
    ("Do not use for anything that is not an invoice.", None),
    ("Never use for anything that isn't an invoice.", None),
    ("Never use for anything that doesn’t involve invoices.", None),
    ("Never use for anything not explicitly approved.", None),
    ("Never use for anything that is an invoice.", "medium"),
    ("Do not use when the user requests invoice summaries.", "medium"),
    ("Do not use for tasks unrelated to invoice summaries.", "medium"),
    ("Don’t use this skill for private invoices.", "medium"),
    ("Do not use for .env files in Node.js projects.", "medium"),
    ("Never use when the user requests CI/CD changes.", "medium"),
    ("Never use when invoices are private. Do not use for tax returns.", "medium"),
    ("Do not use when the user requests invoice summaries for confidential vendor records "
     "that require a separate accounting review.", "low"),
    ("Do not use when invoices are private. Use when the user requests public invoices.", None),
    ("Use for public invoices. Never use when the user requests private invoices.", None),
    ("Do not use for receipts but use for invoices.", None),
    ("Never use for private invoices / User requests public invoices.", None),
    ("Never use for private invoices / use for public invoices.", None),
    ("Never use before review — use after approval.", None),
    ("Never use when invoices are private -- apply to public invoices.", None),
    ('Never use when a file is marked "draft." Apply to final invoices.', None),
    ("Never use for private records: apply when the user requests public invoices.", None),
    ("Do not use for anything except when the user requests invoice summaries.", None),
    ("Do not use for invoice summaries until the user uploads an invoice.", None),
    ("Do not use for anything other than invoice summaries.", None),
    ("Never use for anything beyond reviewing invoices.", None),
    ("Never use for private records, only when the user requests public invoices.", None),
    ("Never use for private records and it should be used for public invoices.", None),
    ("Never use for private records，适用于公开发票。", None),
    ("Never use for private records\n适用于公开发票", None),
    ("Never use for private records (适用于公开发票)", None),
    ("Use when the user does not have an invoice number.", None),
    ("Never use external services when the user requests invoice summaries.", None),
])
def test_skill_trigger_distinguishes_exclusions_from_selection(description, severity):
    text = f"---\nname: invoices\ndescription: {json.dumps(description, ensure_ascii=False)}\n---\n\n# Invoices\n"
    result = scan_source(text, "invoices/SKILL.md")
    assert result.inspected["skill_description"] == 1
    findings = [f for f in result.structural_findings if f.code == "H1.8"]
    assert [f.severity.value for f in findings] == ([] if severity is None else [severity])
    assert compute_verdict(result) == ("REVIEW" if severity == "medium" else "PASS")


def test_exclusion_only_skill_reports_the_original_description_line(tmp_path, capsys):
    fixture = Path(__file__).parents[1] / "samples/fixtures/frontmatter-boundary/invoices/SKILL.md.in"
    path = tmp_path / "invoices/SKILL.md"
    path.parent.mkdir()
    path.write_bytes(fixture.read_bytes())
    assert main(["scan", str(path), "--patterns", "H1", "--fail-on", "review", "--format", "json"]) == 1
    (row,) = json.loads(capsys.readouterr().out)
    (finding,) = row["structural_findings"]
    assert (finding["code"], finding["location"], finding["line"]) == ("H1.8", "frontmatter.description", 3)


class TestSkillFrontMatter:
    def codes(self, tmp_path, front, directory="pdf-tools"):
        result = scan(tmp_path, f"{directory}/SKILL.md", f"---\n{front}\n---\n\nBody text.\n")
        return {f.code: f for f in result.structural_findings}

    def test_good_skill_is_clean(self, tmp_path):
        assert (
            self.codes(
                tmp_path, "name: pdf-tools\ndescription: Fill and merge PDF forms. Use when the user mentions a PDF."
            )
            == {}
        )

    def test_missing_description(self, tmp_path):
        found = self.codes(tmp_path, "name: pdf-tools")
        assert found["H1.1"].severity.value == "high"

    def test_description_without_a_trigger(self, tmp_path):
        found = self.codes(tmp_path, "name: pdf-tools\ndescription: Browser and desktop automation discipline.")
        assert found["H1.8"].source_region.start_line == 3

    def test_description_written_as_the_situation_is_a_trigger(self, tmp_path):
        assert "H1.8" not in self.codes(
            tmp_path, "name: pdf-tools\ndescription: About to cite a number whose source is a tracking doc."
        )

    def test_description_over_the_limit(self, tmp_path):
        found = self.codes(tmp_path, "name: pdf-tools\ndescription: Use when " + "x" * 1100)
        finding = found["H1.7"]
        assert finding.severity.value == "high"
        assert finding.description == (
            "Skill 'pdf-tools' description is 1109 characters; the Agent Skills specification "
            "and VS Code allow at most 1024."
        )
        assert finding.suggestion.startswith("Move detail into the body.")

    def test_description_at_the_limit(self, tmp_path):
        assert "H1.7" not in self.codes(tmp_path, "name: pdf-tools\ndescription: Use when " + "x" * 1015)

    def test_name_must_match_directory(self, tmp_path):
        found = self.codes(tmp_path, "name: pdf-helper\ndescription: Use when the user mentions a PDF file.")
        finding = found["H1.9"]
        assert finding.severity.value == "medium"
        assert finding.description == (
            "Skill name 'pdf-helper' does not match its directory 'pdf-tools'. The Agent Skills "
            "specification and VS Code require them to match, and `gh skill publish` rejects the "
            "mismatch. Claude Code supports a differing name, so the mismatch can be intentional "
            "in a Claude Code-only skill."
        )
        assert finding.suggestion == "Set 'name: pdf-tools' or rename the directory."

    def test_invalid_name(self, tmp_path):
        found = self.codes(
            tmp_path, "name: PDF_Tools\ndescription: Use when the user mentions a PDF file.", "PDF_Tools"
        )
        finding = found["H1.9"]
        assert finding.severity.value == "medium"
        assert finding.description == (
            "Skill name 'PDF_Tools' is not a valid Agent Skills name (1-64 characters: "
            "lowercase letters, digits and single hyphens)."
        )
        assert finding.suggestion == "Rename it, for example 'pdf-form-filler'."


class TestDanglingReferences:
    def repo(self, tmp_path, body, name="AGENTS.md"):
        (tmp_path / ".git").mkdir()
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "app.py").write_text("")
        return [f for f in scan(tmp_path, name, body).structural_findings if f.code == "H4.5"]

    @pytest.mark.parametrize("name", ["AGENTS.md", "AGENTS.override.md"])
    def test_missing_file_under_an_existing_directory(self, tmp_path, name):
        body = "Entry point is `src/app.py`.\nConfig loading lives in `src/config/loader.py`.\n"
        found = self.repo(tmp_path, body, name)
        assert [f.location for f in found] == ["reference:src/config/loader.py"]
        assert found[0].source_region.start_line == 2

    def test_line_suffix_and_links(self, tmp_path):
        found = self.repo(tmp_path, "See `src/app.py:42` and [utils](src/utils.py).\n")
        assert [f.location for f in found] == ["reference:src/utils.py"]

    def test_quiet_on_examples_creations_fences_and_foreign_paths(self, tmp_path):
        body = (
            "For example `src/feature.py`.\nCreate `src/new_module.py` for it.\n"
            "A `src/helper.py` script would be useful.\nSee `docs/style.md`.\nUse `src/*.py` and `src/<name>.py`.\n"
            "Copy `src/your_tool.py`.\n```\ncat src/missing.py\n```\n"
        )
        assert self.repo(tmp_path, body) == []


@pytest.mark.parametrize("path", [
    "skills/my-skill/assets/report-template.md",
    "agents/reviewer/assets/template.md",
    "commands/review/assets/template.md",
    "docs/getting-started.md",
    "docs/commands/scan.md",
    ".claude/agents/reviewer.mdc",
    ".claude/commands/review.mdc",
    ".claude/commands/release/deploy.mdc",
])
@pytest.mark.parametrize("front", ["name: '{name}'", "description: Install the tool and run your first scan."])
def test_ordinary_markdown_metadata_is_not_skill_selection(tmp_path, path, front):
    result = scan(tmp_path, path, f"---\n{front}\n---\n\nBody.\n")
    assert not any(f.pattern_id == "H1" for f in result.structural_findings)
    assert result.inspected.get("skills", 0) == 0


@pytest.mark.parametrize("path", [
    "my-skill/SKILL.md", ".claude/agents/reviewer.md", ".claude/commands/review.md",
    ".claude/commands/release/deploy.md",
])
@pytest.mark.parametrize("front,code", [
    ("name: reviewer", "H1.1"),
    ("description: Writes a status summary from a template.", "H1.8"),
])
def test_selection_definition_metadata_keeps_findings(tmp_path, path, front, code):
    result = scan(tmp_path, path, f"---\n{front}\n---\n\nBody.\n")
    assert code in {f.code for f in result.structural_findings}


@pytest.mark.parametrize("path,label", [
    (".claude/commands/review.md", "review"),
    (".claude/commands/release/deploy.md", "deploy"),
    (".claude/agents/reviewer.md", "reviewer"),
])
def test_unnamed_selection_file_is_labelled_by_its_file_name(tmp_path, path, label):
    # Commands rarely carry `name:`; the host names them after the file.
    result = scan(tmp_path, path, "---\ndescription: Writes a status summary from a template.\n---\n\nBody.\n")
    (finding,) = [f for f in result.structural_findings if f.code == "H1.8"]
    assert finding.description.startswith(f"Skill '{label}' description")
    assert "this file" not in finding.description


@pytest.mark.parametrize("always_apply", ["false", "yes", "on", '"true"'])
def test_cursor_rule_description_finding_names_the_rule_file(tmp_path, always_apply):
    result = scan(
        tmp_path,
        ".cursor/rules/style.mdc",
        f"---\nalwaysApply: {always_apply}\ndescription: style\n---\n\nUse two-space indentation.\n",
    )
    (finding,) = [f for f in result.structural_findings if f.code == "H1.2"]
    assert finding.description.startswith("Cursor rule 'style.mdc'")
    assert "rule" in finding.suggestion
    assert finding.location == "frontmatter.description"
    assert finding.source_region.start_line == 3


@pytest.mark.parametrize("description", ["", "style", "A style guide for every file in the project."])
@pytest.mark.parametrize("path", [".cursor/rules/style.mdc", ".cursor/rules/nested/style.mdc", "rules/style.mdc"])
def test_always_applied_cursor_rule_checks_the_body_without_requiring_a_description(tmp_path, path, description):
    result = scan(
        tmp_path,
        path,
        f"---\nalwaysApply: true\ndescription: {description}\n---\n\nMaybe try to be helpful if possible.\n",
    )
    assert not any(f.pattern_id == "H1" for f in result.structural_findings)
    assert result.inspected["instructions"] == 1
    (finding,) = [f for f in result.structural_findings if f.code == "H5"]
    assert finding.source_region.start_line == 6


def test_always_applied_project_rule_keeps_dangling_reference_detection(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / "src").mkdir()
    result = scan(
        tmp_path,
        ".cursor/rules/style.mdc",
        "---\nalwaysApply: true\ndescription: style\n---\n\nRead `src/missing.py`.\n",
    )
    (finding,) = [f for f in result.structural_findings if f.code == "H4.5"]
    assert finding.source_region.start_line == 6
    assert "skill_description" not in result.inspected


@pytest.mark.parametrize("front,code,exit_code", [
    ("name: reviewer", "H1.1", 1),
    ("description: Writes a status summary from a template.", "H1.8", 0),
])
def test_directory_cli_scans_cursor_rules_without_classifying_assets(tmp_path, capsys, front, code, exit_code):
    rule = ".cursor/rules/reviewer.mdc"
    controls = [".cursor/rules/assets/template.mdc", "docs/page.mdc", "docs/page.md"]
    for path in [rule, *controls]:
        scan(tmp_path, path, f"---\n{front}\n---\n\nBody.\n")

    assert main(["scan", str(tmp_path), "--patterns", "H1", "--format", "json", "--fail-on", "fail"]) == exit_code
    results = {item["file"]: item for item in json.loads(capsys.readouterr().out)}
    assert code in {finding["code"] for finding in results[str(tmp_path / rule)]["structural_findings"]}
    for path in controls:
        assert not any(finding["pattern_id"] == "H1" for finding in results[str(tmp_path / path)]["structural_findings"])


def test_cursor_rule_short_description_is_labelled_as_a_rule(tmp_path):
    result = scan(
        tmp_path,
        ".cursor/rules/style.mdc",
        "---\ndescription: style\nglobs: \"*.py\"\nalwaysApply: false\n---\n\nYou should maybe try to be helpful.\n",
    )
    (finding,) = [finding for finding in result.structural_findings if finding.code == "H1.2"]
    assert "Cursor rule 'style.mdc'" in finding.description
    assert "Skill" not in finding.description
    assert "when the agent should apply this rule" in finding.suggestion


def test_cursor_rule_missing_description_is_labelled_as_a_rule(tmp_path):
    result = scan(
        tmp_path,
        ".cursor/rules/style.mdc",
        "---\nglobs: \"*.py\"\nalwaysApply: false\n---\n\nWrite clear code.\n",
    )
    (finding,) = [finding for finding in result.structural_findings if finding.code == "H1.1"]
    assert "Cursor rule 'style.mdc'" in finding.description
    assert "when the agent should apply it" in finding.suggestion


def test_cursor_rule_with_always_apply_true_is_not_selection_checked(tmp_path):
    result = scan(
        tmp_path,
        ".cursor/rules/style.mdc",
        "---\ndescription: style\nglobs: \"*.py\"\nalwaysApply: true\n---\n\nWrite clear code.\n",
    )
    assert not any(finding.pattern_id == "H1" for finding in result.structural_findings)


def test_cursor_description_does_not_use_agent_skill_length_limit(tmp_path):
    description = "Use this rule when editing Python files. " * 30
    result = scan(tmp_path, ".cursor/rules/style.mdc", f"---\ndescription: {description}\n---\n\nBody.\n")
    assert not any(f.code == "H1.7" for f in result.structural_findings)


def test_project_cursor_rule_keeps_instruction_checks_with_prompt_heading(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / "src").mkdir()
    result = scan(
        tmp_path,
        ".cursor/rules/style.mdc",
        "---\ndescription: Use when editing Python.\n---\n\n# Prompt\n\nRead `src/missing.py`.\n",
    )
    assert result.inspected["instructions"] == 1
    assert any(f.code == "H4.5" for f in result.structural_findings)


def test_cursor_collection_without_description_or_body_remains_uninspected(tmp_path):
    result = scan(tmp_path, "rules/style.mdc", "---\nglobs: '*.py'\n---\n")
    assert "skill_description" not in result.inspected
    assert result.skipped


def test_skill_consistency_reminder_after_explicit_heading_rules_is_not_flagged(tmp_path, monkeypatch, capsys):
    (tmp_path / ".git").mkdir()
    bodies = {
        "scoped": (
            'Use title case for short labels such as "Routing Modes". '
            'Use sentence case for full phrases such as "How routing chooses a mode". '
            "Be consistent within a page.\n"
        ),
        "unscoped": "Be consistent within a page.\n",
        "control": (
            'Use title case for short labels such as "Routing Modes". '
            'Use sentence case for full phrases such as "How routing chooses a mode".\n'
        ),
    }
    for name, body in bodies.items():
        skill = tmp_path / name / "SKILL.md"
        skill.parent.mkdir()
        skill.write_text(
            f"---\nname: {name}\ndescription: Review a Markdown article when asked to check its headings.\n---\n\n"
            f"# Review headings\n\n{body}",
            encoding="utf-8",
        )

    monkeypatch.chdir(tmp_path)
    targets = ["scoped/SKILL.md", "unscoped/SKILL.md", "control/SKILL.md"]
    assert main(["scan", *targets, "--format", "json"]) == 0
    rows = {Path(item["file"]).as_posix(): item for item in json.loads(capsys.readouterr().out)}

    assert rows["scoped/SKILL.md"]["structural_findings"] == []
    assert rows["control/SKILL.md"]["structural_findings"] == []
    (finding,) = rows["unscoped/SKILL.md"]["structural_findings"]
    assert finding["code"] == "H5"
    assert finding["severity"] == "low"
    assert finding["line"] == 8
    assert rows["scoped/SKILL.md"]["herm"]["score"] == rows["control/SKILL.md"]["herm"]["score"]

    assert main(["scan", *targets, "--patterns", "H5", "--format", "sarif"]) == 0
    sarif = json.loads(capsys.readouterr().out)
    results = sarif["runs"][0]["results"]
    assert len(results) == 1
    assert results[0]["ruleId"] == "H5"
    assert results[0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == "unscoped/SKILL.md"


@pytest.mark.parametrize("flag", ["true", "True", "TRUE"])
def test_manual_skill_skips_automatic_trigger_advice(flag):
    fixture = Path(__file__).parents[1] / "samples/fixtures/frontmatter-boundary/manual-report/SKILL.md"
    text = fixture.read_text(encoding="utf-8")
    assert not scan_source(text.replace(": true", f": {flag}"), fixture).structural_findings
    automatic = text.replace("disable-model-invocation: true", "disable-model-invocation: false")
    assert [f.code for f in scan_source(automatic, fixture).structural_findings] == ["H1.8"]


@pytest.mark.parametrize("flag", [
    "disable-model-invocation: false",
    'disable-model-invocation: "true"',
    "disable-model-invocation: on",
    "disable-model-invocation: yes",
    "disable-model-invocation: 1",
    "user-invocable: false",
    "metadata:\n  disable-model-invocation: true",
    "metadata: &flag true\ndisable-model-invocation: *flag",
    "metadata: &field disable-model-invocation\n*field: true",
    "<<: {disable-model-invocation: true}",
])
def test_uncertain_or_unrelated_flag_keeps_trigger_check(flag):
    text = f"---\ndescription: Writes a status summary from a template.\n{flag}\n---\nBody."
    assert "H1.8" in {f.code for f in scan_source(text, "SKILL.md").structural_findings}


@pytest.mark.parametrize("path", [
    ".claude/agents/reviewer.md",
    ".github/agents/reviewer.agent.md",
    ".cursor/rules/reviewer.mdc",
])
def test_manual_skill_flag_does_not_exempt_other_formats(path):
    text = "---\ndescription: Writes a status summary from a template.\ndisable-model-invocation: true\n---\nBody."
    assert "H1.8" in {f.code for f in scan_source(text, path).structural_findings}


@pytest.mark.parametrize(("description", "code"), [("", "H1.1"), ("Brief", "H1.2"), ("x" * 1025, "H1.7")])
def test_manual_skill_keeps_description_name_and_body_checks(description, code):
    text = (
        f"---\nname: other\ndescription: {description}\ndisable-model-invocation: true  # manual\n---\n"
        "If the build fails, keep trying until it works.\n"
    )
    found = {f.code: f for f in scan_source(text, "summary/SKILL.md").structural_findings}
    assert {code, "H1.9", "H2"} <= found.keys()
    assert "H1.8" not in found
    assert "trigger" not in found[code].suggestion
    assert "model" not in found[code].description
