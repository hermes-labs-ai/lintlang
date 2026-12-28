"""Run tests with abt-core and LintLang installed in an isolated environment."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from abt.doctor.models import DoctorReport
from abt.doctor.registry import discover_plugin_rules
from lintlang_abt_doctor import rule


def agent(directory: Path, name: str, body: str, description: str = "Help the user.") -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.md"
    path.write_text(f"---\ndescription: {description}\n---\n{body}\n", encoding="utf-8")
    return path


class AdvisoryTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "abt.yaml").write_text("paths:\n  agents: custom/agents\n", encoding="utf-8")
        self.agents = self.root / "custom/agents"

    def run_rule(self):
        return rule.evaluate(project_root=self.root, config=None)

    def test_native_entrypoint_is_instance(self):
        self.assertIs(discover_plugin_rules()[rule.name], rule)

    def test_custom_path_and_no_duplicate_h2(self):
        agent(self.agents, "bad", "Be concise. Keep trying until it works.")
        agent(self.agents, "retry_only", "Keep trying until it works.")
        agent(self.root / "agents", "wrong_dir", "Be concise.")
        agent(self.agents, "clean", "Summarize the report in three sentences.")
        findings = self.run_rule()
        self.assertEqual(len(findings), 1)
        f = findings[0]
        self.assertEqual(
            (f.agent, f.rule, f.severity, f.subject),
            (
                "(project)",
                rule.name,
                "info",
                "custom/agents/bad.md",
            ),
        )
        self.assertIn("H5: 1", f.message)
        self.assertNotIn("H2", f.message)
        self.assertNotIn("Keep trying", f.message)
        self.assertNotIn("Be concise", f.message)

    def test_context_boundary_check(self):
        agent(self.agents, "memory", "Always remember everything across sessions.")
        findings = self.run_rule()
        self.assertEqual(len(findings), 1)
        self.assertIn("H4: 2", findings[0].message)

    def test_source_scope_ignore_frontmatter_and_comments(self):
        agent(self.agents, "ignore_me", "Be concise.")
        agent(self.agents, "metadata", "Summarize in three sentences.", description="Be concise.")
        agent(self.agents, "comment", "<!-- Be concise. -->\nSummarize in three sentences.")
        (self.agents / "notes.md").write_text("Be concise.", encoding="utf-8")
        (self.root / ".abtignore").write_text("ignore_me.md\n", encoding="utf-8")
        self.assertEqual(self.run_rule(), [])

    def test_findings_are_deterministic_and_suppressible_without_changing_gates(self):
        agent(self.agents, "b", "Be concise.")
        agent(self.agents, "a", "Be concise.")
        first = self.run_rule()
        self.assertEqual(first, self.run_rule())
        self.assertEqual([f.subject for f in first], ["custom/agents/a.md", "custom/agents/b.md"])
        report = DoctorReport(tuple(first), agents_checked=2)
        self.assertEqual(report.count_at_or_above("warning"), 0)
        self.assertEqual(report.count_at_or_above("error"), 0)
        muted = report.without_disabled({}, everywhere=[rule.name])
        self.assertEqual(muted.findings, ())
        self.assertEqual(muted.suppressed, 2)
        self.assertNotEqual(first[0].baseline_key, first[1].baseline_key)

    def test_external_dir_is_explicitly_skipped(self):
        (self.root / "abt.yaml").write_text("paths:\n  agents: ../outside\n", encoding="utf-8")
        findings = self.run_rule()
        self.assertEqual(len(findings), 1)
        self.assertIn("outside the project", findings[0].message)

    def test_external_symlink_is_explicitly_skipped(self):
        self.agents.mkdir(parents=True)
        with TemporaryDirectory() as outside:
            external = agent(Path(outside), "outside", "Be concise.")
            (self.agents / "linked.md").symlink_to(external)
            findings = self.run_rule()
        self.assertEqual(len(findings), 1)
        self.assertIn("outside the project", findings[0].message)
        self.assertNotIn(str(external), findings[0].message)
