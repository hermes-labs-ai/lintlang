"""Opt-in, source-only LintLang advisory for abt doctor."""

from __future__ import annotations

from collections import Counter
from os.path import abspath
from pathlib import Path
from typing import Any

from abt.doctor.models import PROJECT_SCOPE, DoctorFinding
from abt.infra.ignore import filter_discovered_paths
from abt.infra.yaml.frontmatter import split_yaml_frontmatter, strip_html_comments
from abt.project import ProjectContext

from lintlang import AgentConfig, scan_config


class LintLangPromptAdvisory:
    name = "lintlang_prompt_advisory"
    description = "Advisory LintLang H4/H5 checks on authored Markdown agent prompts."

    def _finding(self, subject: str, message: str, tip: str = "") -> DoctorFinding:
        return DoctorFinding(
            agent=PROJECT_SCOPE,
            rule=self.name,
            severity="info",
            message=message,
            tip=tip,
            subject=subject,
        )

    def evaluate(self, *, project_root: Path, config: Any) -> list[DoctorFinding]:
        # The native plugin hook has no manifest or selection; this is a
        # project-level authored-source audit, not a second compile.
        del config
        root = project_root.resolve()
        agents_dir = Path(abspath(ProjectContext.from_root(root).agents_dir))
        if not agents_dir.is_relative_to(root) or not agents_dir.resolve().is_relative_to(root):
            return [self._finding("paths.agents", "LintLang skipped an agent directory outside the project.")]
        findings: list[DoctorFinding] = []
        paths = filter_discovered_paths(sorted(agents_dir.rglob("*.md")), root)
        for path in paths:
            subject = path.relative_to(root).as_posix()
            if not path.resolve().is_relative_to(root):
                findings.append(self._finding(subject, "LintLang skipped a Markdown source outside the project."))
                continue
            if not path.is_file():
                continue
            try:
                source = path.read_text(encoding="utf-8-sig")
            except (OSError, UnicodeError):
                findings.append(self._finding(subject, "LintLang could not read this Markdown source."))
                continue
            frontmatter = split_yaml_frontmatter(source)
            if not frontmatter.has_closing_delimiter or not frontmatter.yaml_ok:
                continue
            description = frontmatter.data.get("description")
            if not isinstance(description, str) or not description.strip():
                continue
            body = strip_html_comments(frontmatter.remainder).strip()
            if not body:
                continue
            # H2 remains abt's built-in unbounded retry rule. H4/H5 are
            # complementary, intentionally advisory, and never send text.
            result = scan_config(AgentConfig(system_prompt=body, kind="prompt"), patterns=["H4", "H5"])
            counts = Counter(f.pattern_id for f in result.structural_findings)
            if not counts:
                continue
            summary = ", ".join(f"{key}: {count}" for key, count in sorted(counts.items()))
            tips = []
            if "H4" in counts:
                tips.append("Specify which messages or sessions the agent may reuse.")
            if "H5" in counts:
                tips.append("Replace vague instructions with measurable steps or limits.")
            findings.append(
                self._finding(
                    subject,
                    f"{subject}: LintLang authored-prompt findings ({summary}).",
                    " ".join(tips),
                )
            )
        return findings


rule = LintLangPromptAdvisory()
