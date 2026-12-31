"""Where "if needed" is ordinary prose, and where it leaves a prompt vague."""

import json

import pytest

from lintlang.cli import main

CONDITIONALS = ["if needed", "as needed", "when possible", "when appropriate", "if necessary", "when relevant"]


def h5(tmp_path, capsys, name, text):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    main(["scan", str(path), "--format", "json"])
    (row,) = json.loads(capsys.readouterr().out)
    assert row["input_error"] is None
    return [(f["severity"], f["location"], f["description"]) for f in row["structural_findings"] if f["code"] == "H5"]


@pytest.mark.parametrize("phrase", CONDITIONALS)
@pytest.mark.parametrize("name", ["AGENTS.md", "CLAUDE.md", ".cursor/rules/a.mdc", ".claude/rules/a.md", "a/SKILL.md"])
def test_instruction_documents_may_use_conditionals(tmp_path, capsys, name, phrase):
    header = "---\nname: a\ndescription: Use when the user asks for a crate.\n---\n" if name.endswith("SKILL.md") else ""
    assert h5(tmp_path, capsys, name, f"{header}# Steps\n\nCreate or update the crate {phrase}.\n") == []


@pytest.mark.parametrize("phrase", CONDITIONALS)
def test_prompts_still_report_conditionals(tmp_path, capsys, phrase):
    for name, text in {
        "prompt.txt": f"You are a helpful assistant. Use the search tool {phrase}.\n",
        "agent.yaml": f"system_prompt: You are an assistant. Use the search tool {phrase}.\n",
    }.items():
        found = h5(tmp_path, capsys, name, text)
        assert [(severity, location) for severity, location, _ in found] == [("low", "system_prompt")]


def test_descriptions_still_report_conditionals(tmp_path, capsys):
    skill = "---\nname: a\ndescription: Use when appropriate to review code.\n---\nReport each error once.\n"
    assert h5(tmp_path, capsys, "a/SKILL.md", skill)[0][:2] == ("low", "skill.description")
    tools = json.dumps({"tools": [{"name": "search", "description": "Search the orders table as needed.",
                                   "inputSchema": {"type": "object"}}]})
    assert h5(tmp_path, capsys, "tools.json", tools)[0][:2] == ("low", "tool:search.description")


@pytest.mark.parametrize("phrase", ["Be thorough", "Be careful", "Use common sense", "Keep it simple",
                                    "Err on the side of caution"])
def test_instruction_documents_still_report_other_vague_wording(tmp_path, capsys, phrase):
    found = h5(tmp_path, capsys, "AGENTS.md", f"# Review\n\n{phrase}.\n")
    assert [severity for severity, _, _ in found] == ["low"]


@pytest.mark.parametrize("text", [
    "Ask for approval if needed.",
    "Ask the user for permission\nwhen appropriate.",
    "Request sign-off from the owner if necessary, then continue.",
    "Install it with the user's approval as needed.",
    "Confirm with the user when appropriate.",
    "Delete the old records if needed.",
    "1. Stop the server.\n2. Delete its data directory if necessary.",
    "If needed, delete the branch.",
    "**If necessary**, ask for confirmation.",
    "Stop the job and refund the customer when appropriate.",
    "You may purchase credits if needed.",
    "- Send the report to the customer when relevant.",
    "Then publish the package if appropriate.",
    "Once the pull request is merged, delete the branch if needed.",
    "Otherwise, refund the customer if necessary.",
    "Feel free to delete the branch if needed.",
    "Check the logs and, if necessary, delete the cache.",
    "Then, if needed, delete the branch.",
    # The word is enough. LintLang does not judge what the sentence does with it.
    "Delete the build folder, and create it again if needed.",
    "The dialog can send a message if needed.",
    "## Cleanup\nDelete the production database if needed.",
    "## Cleanup\nIf needed, delete the database.",
    "\n## Cleanup\nDelete the production database if needed.",
    "\n\n## Cleanup\n\nIf needed, delete the database.",
    "\n## Cleanup\n- Delete the database if needed.",
    "Approve the payment if needed.",
    "Drop the production database if needed.",
    "Revoke administrator access if necessary.",
    "Grant admin privileges when appropriate.",
    "Delete customer records if needed.",
    "If needed, drop the `users` table.",
    "Drop the staging tables and restore the dump if needed.",
    "Truncate the orders table when necessary.",
    "Grant access to the bucket as needed.",
    "Revoke the user's API key if needed.",
    "Authorize the transfer when appropriate.",
    "Make the payment if needed.",
])
def test_instruction_documents_report_a_conditional_that_hides_a_decision(tmp_path, capsys, text):
    ((severity, _, _),) = h5(tmp_path, capsys, "AGENTS.md", f"# Steps\n\nRun the tests.\n{text}\n")
    assert severity == "low"


@pytest.mark.parametrize("text", [
    "Create the directory if needed.",
    "Remove unused imports if needed.",
    "Ask for approval. Create the directory if needed.",
    "Never delete user data. Paginate if needed.",
    "- Ask for approval before a release\n- Widen the window if needed",
    "Add a helper for deletion recovery if needed.",
    "If needed, create the directory. Delete nothing.",
    "Read the post-install notes when relevant.",
    "| Approval | read the notes if needed |",
    "Drop the trailing comma if needed.",
    "Drop the table of contents if needed.",
    "Drop duplicate rows if needed.",
    "Truncate the table output if needed.",
    "Drag and drop the table if needed.",
    "Use a drop-down for the table if needed.",
    "Grant the reader some context if needed.",
    "Mention the grant number if needed.",
    "Revoke the object URL if needed.",
    "Open the database if needed.",
    "Check the access log if needed.",
    "Update the payment module if needed.",
    "Use an approved library if needed.",
])
def test_instruction_documents_stay_quiet_about_an_ordinary_step(tmp_path, capsys, text):
    assert h5(tmp_path, capsys, "AGENTS.md", f"# Steps\n\nRun the tests.\n\n{text}\n") == []
