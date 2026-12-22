"""Exercise the installed example through abt's public doctor command."""

import json
import shutil
import subprocess
import sysconfig
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase


class DoctorCliTests(TestCase):
    def doctor(self, root: Path, *args: str) -> dict:
        abt = shutil.which("abt", path=sysconfig.get_path("scripts"))
        self.assertIsNotNone(abt, "Install abt-core in the test environment")
        result = subprocess.run(
            [abt, "doctor", "--format", "json", "--fail-on", "warning", *args],
            cwd=root,
            env={"HOME": str(root), "TMPDIR": str(root)},
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        return report

    def test_project_advisory_suppression_and_rewrite(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "abt.yaml"
            paths = "paths: {agents: custom/agents}\n"
            config.write_text(paths, encoding="utf-8")
            source = root / "custom/agents/summary.md"
            source.parent.mkdir(parents=True)
            header = "---\ndescription: Summarizes support tickets for the team.\n---\n"
            source.write_text(header + "Use all conversation history for every ticket. Be concise.\n", encoding="utf-8")

            report = self.doctor(root)
            self.assertEqual(report["agents_checked"], 1)
            (finding,) = report["findings"]
            self.assertEqual(finding["rule"], "lintlang_prompt_advisory")
            self.assertEqual(finding["agent"], "(project)")
            self.assertEqual(finding["subject"], "custom/agents/summary.md")
            self.assertEqual(finding["severity"], "info")
            self.assertIn("H4: 1, H5: 1", finding["message"])
            self.assertNotIn("Use all conversation history", str(report))
            self.assertNotIn("Be concise", str(report))

            config.write_text(paths + "config:\n  doctor:\n    disable: [lintlang_prompt_advisory]\n", encoding="utf-8")
            muted = self.doctor(root)
            self.assertEqual(muted["findings"], [])
            self.assertEqual(muted["suppressed_findings"], [finding])

            config.write_text(paths, encoding="utf-8")
            source.write_text(header + "Summarize only the current ticket in three sentences.\n", encoding="utf-8")
            clean = self.doctor(root)
            self.assertEqual(clean["findings"], [])
            self.assertEqual(clean["suppressed"], 0)

    def test_native_retry_and_project_scope(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "abt.yaml").write_text("paths: {agents: agents}\n", encoding="utf-8")
            agents = root / "agents"
            agents.mkdir()
            (agents / "router.md").write_text(
                "---\ndescription: Routes tickets to triage.\nsubagents: [triage]\n---\nKeep trying until it works.\n",
                encoding="utf-8",
            )
            (agents / "triage.md").write_text(
                "---\ndescription: Classifies customer tickets.\n---\nBe concise.\n", encoding="utf-8"
            )
            (agents / "invoice.md").write_text(
                "---\ndescription: Summarizes invoices.\n---\nSummarize the invoice in one paragraph.\n",
                encoding="utf-8",
            )

            report = self.doctor(root)
            self.assertEqual(report["agents_checked"], 3)
            self.assertCountEqual(
                [(f["agent"], f["rule"]) for f in report["findings"]],
                [("router", "unbounded_retry_language"), ("(project)", "lintlang_prompt_advisory")],
            )

            # abt 0.0.1 narrows its own checks but passes no selection to project rules.
            selected = self.doctor(root, "-s", "invoice")
            self.assertEqual(selected["agents_checked"], 1)
            (finding,) = selected["findings"]
            self.assertEqual(finding["subject"], "agents/triage.md")
            self.assertEqual(finding["rule"], "lintlang_prompt_advisory")
