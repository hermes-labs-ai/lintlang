import json
from os.path import basename

from SublimeLinter.lint import ERROR, WARNING, Linter, LintMatch


class Lintlang(Linter):
    cmd = ("lintlang", "scan", "--format", "json", "--stdin-filename", "${file}", "-")
    defaults = {"selector": "text.html.markdown"}

    @classmethod
    def can_lint_view(cls, view, settings):
        filename = view.file_name()
        return (
            bool(filename)
            and basename(filename) in {"AGENTS.md", "CLAUDE.md", "GEMINI.md", "SKILL.md"}
            and super().can_lint_view(view, settings)
        )

    def parse_output(self, proc, virtual_view):
        try:
            [report] = json.loads(proc.stdout or "")
            findings = report["structural_findings"]
            if not isinstance(findings, list):
                raise ValueError("Expected a list of findings")
        except (KeyError, TypeError, ValueError):
            report = {"input_error": "LintLang returned no scan report. Check the configured executable."}
            findings = []

        problem = report.get("input_error")
        if problem or report.get("verdict") == "ERROR":
            findings = [{
                "code": "LINTLANG",
                "description": problem or "LintLang could not inspect this buffer.",
                "severity": "high",
            }]

        for finding in findings:
            match = LintMatch(
                line=(finding.get("line") or 1) - 1,
                error_type=ERROR if finding["severity"] in {"critical", "high"} else WARNING,
                code=finding["code"],
                message=finding["description"],
            )
            diagnostic = self.process_match(match, virtual_view)
            if diagnostic is not None:
                yield diagnostic
