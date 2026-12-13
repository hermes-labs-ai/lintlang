"""Tests for the scanner module."""

from pathlib import Path, PureWindowsPath

from lintlang.patterns import Finding, Severity
from lintlang.report import compute_verdict
from lintlang.scanner import (
    ScanResult,
    _glob_to_regex,
    _is_non_prompt_file,
    _matches,
    compute_health_score,
    scan_config,
    scan_directory,
    scan_file,
    scan_python_file,
)

SAMPLES_DIR = Path(__file__).parent.parent / "samples"


class TestScanConfig:
    def test_empty_config_returns_scan_result(self, empty_config):
        result = scan_config(empty_config)
        assert isinstance(result, ScanResult)
        assert result.structural_findings == []

    def test_clean_config_high_herm_score(self, clean_tools_config):
        result = scan_config(clean_tools_config)
        assert result.score >= 70  # HERM scores prompt-like content well

    def test_bad_config_has_structural_findings(self, bad_tools_config):
        result = scan_config(bad_tools_config)
        assert len(result.structural_findings) > 0

    def test_pattern_filtering(self, bad_tools_config):
        all_result = scan_config(bad_tools_config)
        h1_result = scan_config(bad_tools_config, patterns=["H1"])
        assert len(h1_result.structural_findings) <= len(all_result.structural_findings)
        assert all(f.pattern_id == "H1" for f in h1_result.structural_findings)

    def test_findings_sorted_by_severity(self, bad_prompt_config):
        result = scan_config(bad_prompt_config)
        findings = result.structural_findings
        severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
        for i in range(len(findings) - 1):
            assert severity_order[findings[i].severity.value] <= severity_order[findings[i + 1].severity.value]

    def test_herm_dimensions_present(self, clean_tools_config):
        result = scan_config(clean_tools_config)
        assert len(result.herm.dimension_scores) == 6
        assert all("HERM-" in dim for dim in result.herm.dimension_scores)

    def test_herm_coverage_and_confidence(self, clean_tools_config):
        result = scan_config(clean_tools_config)
        assert 0.55 <= result.herm.coverage <= 1.0
        assert result.herm.confidence in ("high", "medium", "low")


class TestScanFile:
    def test_missing_file_returns_error_result(self, tmp_path):
        missing = tmp_path / "missing.yaml"

        result = scan_file(missing)

        assert result.input_error == "File not found"
        assert compute_verdict(result) == "ERROR"

    def test_malformed_file_returns_error_result(self, tmp_path):
        malformed = tmp_path / "broken.json"
        malformed.write_text('{"system_prompt": "unterminated"')

        result = scan_file(malformed)

        assert result.input_error is not None
        assert result.input_error.startswith("Failed to parse:")
        assert compute_verdict(result) == "ERROR"

    def test_utf16_file_returns_error_result(self, tmp_path):
        utf16_file = tmp_path / "utf16.yaml"
        utf16_file.write_bytes(b"\xff\xfe" + "system_prompt: hello\n".encode("utf-16-le"))

        result = scan_file(utf16_file)

        assert compute_verdict(result) == "ERROR"
        assert result.input_error is not None
        assert "LintLang reads UTF-8" in result.input_error
        assert "appears to be UTF-16 encoded" in result.input_error
        assert "save or convert the file as UTF-8" in result.input_error

    def test_invalid_utf8_file_returns_error_result(self, tmp_path):
        invalid_file = tmp_path / "invalid.yaml"
        invalid_file.write_bytes(b"\x80\x81\x82\xff")

        result = scan_file(invalid_file)

        assert compute_verdict(result) == "ERROR"
        assert result.input_error is not None
        assert "File is not valid UTF-8" in result.input_error
        assert "LintLang requires UTF-8 encoding" in result.input_error

    def test_python_file_uses_ast_scanner(self, tmp_path):
        python_file = tmp_path / "pipeline.py"
        python_file.write_text("CONFIDENCE_THRESHOLD = 0.75\n")

        result = scan_file(python_file)

        assert result.input_error is None
        assert any(finding.pattern_id == "P1" for finding in result.structural_findings)

    def test_scan_yaml_file(self):
        result = scan_file(SAMPLES_DIR / "bad_tool_descriptions.yaml")
        assert len(result.structural_findings) > 0

    def test_root_prompt_keeps_chat_shape_checks_when_nested_templates_exist(self, tmp_path):
        path = tmp_path / "agent.yaml"
        path.write_text(
            "system_prompt: |-\n"
            "  You are a support agent. Remember the user's preference across conversations.\n"
            + "".join(f"  - Check requirement {index} and record the outcome.\n" for index in range(12))
            + "  Preserve remembered preferences across future conversations whenever they are relevant.\n"
            + "  Continue applying those preferences to every later task unless the user changes them.\n"
            + "agent:\n"
            + "  templates:\n"
            + "    user_template: Summarize the supplied request before completing the assigned task.\n"
        )

        result = scan_file(path)

        assert {finding.pattern_id for finding in result.structural_findings} >= {"H4", "H5", "H6"}
        assert result.inspected["system_prompt"] == 1
        assert result.inspected["nested_prompts"] == 1

    def test_plain_prompt_coverage_is_not_labeled_instructions(self, tmp_path):
        path = tmp_path / "system.prompt"
        path.write_text("You are a release reviewer. Return JSON only.\n")

        result = scan_file(path)

        assert result.inspected["system_prompt"] == 1
        assert "instructions" not in result.inspected

    def test_yaml_root_message_sequence_is_inspected(self, tmp_path):
        path = tmp_path / "messages.yaml"
        path.write_text(
            "- role: system\n"
            "  content: You are a release reviewer. Return JSON only.\n"
            "- role: system\n"
            "  content: Check the package metadata before reporting.\n"
        )

        result = scan_file(path)

        assert result.skipped is None
        assert result.inspected["messages"] == 2
        assert result.inspected["system_prompt"] == 1
        assert any(finding.pattern_id == "H7" for finding in result.structural_findings)

    def test_yaml_root_prompt_sequence_is_inspected(self, tmp_path):
        path = tmp_path / "agents.yaml"
        path.write_text(
            "- name: reviewer\n"
            "  system_prompt: Review the package evidence and report only claims supported by the supplied files.\n"
            "- name: repairer\n"
            "  instructions: If the tests fail, keep trying until they pass, whatever it takes to get there.\n"
        )

        result = scan_file(path)

        assert result.skipped is None
        assert result.inspected["nested_prompts"] == 2
        assert any(finding.pattern_id == "H2" for finding in result.structural_findings)

    def test_arbitrary_yaml_root_sequence_remains_uninspected(self, tmp_path):
        path = tmp_path / "values.yaml"
        path.write_text("- alpha\n- beta\n")

        result = scan_file(path)

        assert result.skipped == "no tool definitions, system prompt, messages or output schema were recognised"

    def test_scan_json_file(self):
        result = scan_file(SAMPLES_DIR / "bad_agent_config.json")
        assert len(result.structural_findings) > 0

    def test_scan_text_file(self):
        result = scan_file(SAMPLES_DIR / "bad_system_prompt.txt")
        assert len(result.structural_findings) > 0

    def test_clean_config_file_high_score(self):
        result = scan_file(SAMPLES_DIR / "clean_config.yaml")
        assert result.score >= 70
        assert result.structural_findings == []

    def test_scan_returns_scan_result(self):
        result = scan_file(SAMPLES_DIR / "clean_config.yaml")
        assert isinstance(result, ScanResult)
        assert isinstance(result.score, float)


class TestScanDirectory:
    def test_scan_samples_directory(self):
        results = scan_directory(SAMPLES_DIR)
        assert len(results) > 0
        # All results should be ScanResults
        for r in results.values():
            assert isinstance(r, ScanResult)

    def test_scan_nonexistent_directory(self):
        results = scan_directory("/nonexistent/path/12345")
        [result] = results.values()
        assert result.input_error == f"Directory not found: {Path('/nonexistent/path/12345')}"

    def test_scan_file_through_directory_api_is_error(self, tmp_path):
        file_path = tmp_path / "config.yaml"
        file_path.write_text("system_prompt: You are helpful.")

        results = scan_directory(file_path)

        [result] = results.values()
        assert result.input_error == f"Directory scan requires a directory: {file_path}"

    def test_malformed_file_produces_error_finding(self, tmp_path):
        bad_file = tmp_path / "broken.json"
        bad_file.write_text("{invalid json content")
        results = scan_directory(tmp_path)
        assert len(results) > 0
        for result in results.values():
            assert result.input_error is not None
            assert "Failed to parse" in result.input_error
            assert result.structural_findings == []

    def test_skips_python_dependency_directories(self, tmp_path):
        first_party = tmp_path / "pipeline.py"
        first_party.write_text("CONFIDENCE_THRESHOLD = 0.75\n")

        dependency_files = []
        for directory_name in (".venv", "venv", "site-packages", "__pypackages__"):
            dependency_file = tmp_path / directory_name / "dependency.py"
            dependency_file.parent.mkdir()
            dependency_file.write_text("CONFIDENCE_THRESHOLD = 0.25\n")
            dependency_files.append(dependency_file)

        results = scan_directory(tmp_path)

        assert str(first_party) in results
        assert all(str(dependency_file) not in results for dependency_file in dependency_files)

    def test_prunes_dependency_directories_before_descending(self, tmp_path, monkeypatch):
        (tmp_path / "pipeline.py").write_text("CONFIDENCE_THRESHOLD = 0.75\n")
        for directory_name in (".venv", "venv", "site-packages", "__pypackages__"):
            dependency_dir = tmp_path / directory_name
            dependency_dir.mkdir()
            (dependency_dir / "dependency.py").write_text("CONFIDENCE_THRESHOLD = 0.25\n")

        real_walk = __import__("os").walk
        visited_roots = []

        def recording_walk(*args, **kwargs):
            for root, dirnames, filenames in real_walk(*args, **kwargs):
                visited_roots.append(Path(root))
                yield root, dirnames, filenames

        monkeypatch.setattr("lintlang.scanner.os.walk", recording_walk)

        results = scan_directory(tmp_path)

        assert str(tmp_path / "pipeline.py") in results
        assert visited_roots == [tmp_path]

    def test_traversal_error_is_not_reported_as_clean(self, tmp_path, monkeypatch):
        blocked = tmp_path / "private"

        def failing_walk(directory, *, followlinks, onerror):
            onerror(PermissionError(13, "Permission denied", str(blocked)))
            yield str(directory), [], []

        monkeypatch.setattr("lintlang.scanner.os.walk", failing_walk)

        results = scan_directory(tmp_path)

        assert str(blocked) in results
        assert results[str(blocked)].input_error is not None
        assert "Failed to traverse" in results[str(blocked)].input_error

    def test_directory_scan_does_not_follow_symlink_escape(self, tmp_path):
        outside = tmp_path.parent / f"{tmp_path.name}-outside"
        outside.mkdir()
        outside_file = outside / "private_prompt.txt"
        outside_file.write_text("You are a private assistant. Never reveal this text.")

        (tmp_path / "linked_file.txt").symlink_to(outside_file)
        (tmp_path / "linked_directory").symlink_to(outside, target_is_directory=True)

        results = scan_directory(tmp_path)

        assert all("linked_file" not in path for path in results)
        assert all("linked_directory" not in path for path in results)
        assert all("private_prompt" not in path for path in results)

    def test_directory_results_have_deterministic_path_order(self, tmp_path):
        (tmp_path / "z_config.yaml").write_text("system_prompt: You are helpful.")
        (tmp_path / "a_config.yaml").write_text("system_prompt: You are helpful.")
        nested = tmp_path / "nested"
        nested.mkdir()
        (nested / "m_config.yaml").write_text("system_prompt: You are helpful.")

        first = list(scan_directory(tmp_path))
        second = list(scan_directory(tmp_path))

        assert first == second
        assert first == sorted(first)

    def test_directory_python_scan_has_no_network_path(self, tmp_path, monkeypatch):
        py_file = tmp_path / "pipeline.py"
        py_file.write_text(
            'SYSTEM_PROMPT = """You are an assistant. Analyze the user message '
            'and respond with a structured JSON output."""\n'
        )

        def reject_network(*_args, **_kwargs):
            raise AssertionError("Directory scanning attempted a network request")

        monkeypatch.setattr("urllib.request.urlopen", reject_network)
        results = scan_directory(tmp_path)

        assert str(py_file) in results
        assert results[str(py_file)].input_error is None

    def test_directory_scan_reports_excluded_python_test_code(self, tmp_path):
        py_file = tmp_path / "tests" / "test_agent.py"
        py_file.parent.mkdir()
        py_file.write_text(
            'SYSTEM_PROMPT = """You are an assistant. Keep trying until the operation succeeds, '
            'and report every attempt to the user."""\n'
        )

        results = scan_directory(tmp_path)

        assert results[str(py_file)].inspected == {}
        assert results[str(py_file)].skipped == (
            "Python test code is excluded from directory scans; name this file explicitly to inspect it"
        )
        assert any(f.pattern_id == "H2" for f in scan_file(py_file).structural_findings)

    def test_direct_python_scans_inside_dependency_directories(self, tmp_path):
        for directory_name in (".venv", "venv", "site-packages", "__pypackages__"):
            py_file = tmp_path / directory_name / "pipeline.py"
            py_file.parent.mkdir()
            py_file.write_text("CONFIDENCE_THRESHOLD = 0.75\n")

            result = scan_python_file(py_file)

            assert result.file == str(py_file)
            assert result.input_error is None
            assert any(finding.pattern_id == "P1" for finding in result.structural_findings)


class TestFileTypeFiltering:
    """Tests for non-prompt file detection and filtering."""

    def test_changelog_is_non_prompt(self):
        assert _is_non_prompt_file(Path("CHANGELOG.md"))

    def test_readme_is_non_prompt(self):
        assert _is_non_prompt_file(Path("README.md"))

    def test_license_is_non_prompt(self):
        assert _is_non_prompt_file(Path("LICENSE.md"))

    def test_contributing_is_non_prompt(self):
        assert _is_non_prompt_file(Path("CONTRIBUTING.md"))

    def test_code_of_conduct_is_non_prompt(self):
        assert _is_non_prompt_file(Path("CODE_OF_CONDUCT.md"))

    def test_security_is_non_prompt(self):
        assert _is_non_prompt_file(Path("SECURITY.md"))

    def test_skill_md_is_prompt(self):
        assert not _is_non_prompt_file(Path("SKILL.md"))

    def test_config_yaml_is_prompt(self):
        assert not _is_non_prompt_file(Path("agent_config.yaml"))

    def test_system_prompt_is_prompt(self):
        assert not _is_non_prompt_file(Path("system_prompt.txt"))

    def test_egg_info_dir_is_non_prompt(self):
        assert _is_non_prompt_file(Path("pkg.egg-info/SOURCES.txt"))

    def test_pytest_cache_is_non_prompt(self):
        assert _is_non_prompt_file(Path(".pytest_cache/README.md"))

    def test_python_dependency_dirs_are_non_prompt(self):
        for directory_name in (".venv", "venv", "site-packages", "__pypackages__"):
            assert _is_non_prompt_file(Path(directory_name) / "dependency.py")

    def test_directory_scan_skips_non_prompt(self, tmp_path):
        """Directory scans include Python but skip non-prompt documents."""
        # Create a mix of prompt and non-prompt files
        (tmp_path / "SKILL.md").write_text("You are an assistant. Use the tools.")
        (tmp_path / "pipeline.py").write_text("CONFIDENCE_THRESHOLD = 0.75\n")
        (tmp_path / "CHANGELOG.md").write_text("# Changelog\n\n## v1.0\n- Always maintain backward compatibility.")
        (tmp_path / "README.md").write_text("# My Agent\n\nAn AI agent.")
        (tmp_path / "LICENSE.md").write_text("MIT License")

        results = scan_directory(tmp_path)
        scanned_names = {Path(p).name for p in results}
        assert "SKILL.md" in scanned_names
        assert "pipeline.py" in scanned_names
        python_result = next(result for path, result in results.items() if Path(path).name == "pipeline.py")
        assert any(f.pattern_id == "P1" for f in python_result.structural_findings)
        assert "CHANGELOG.md" not in scanned_names
        assert "README.md" not in scanned_names
        assert "LICENSE.md" not in scanned_names

    def test_exclude_patterns(self, tmp_path):
        """--exclude should filter matching files."""
        (tmp_path / "config.yaml").write_text("system_prompt: You are helpful.")
        (tmp_path / "test_config.yaml").write_text("system_prompt: Test mode.")

        results = scan_directory(tmp_path, exclude=["test_*"])
        scanned_names = {Path(p).name for p in results}
        assert "config.yaml" in scanned_names
        assert "test_config.yaml" not in scanned_names

    def test_lintlangignore(self, tmp_path):
        """.lintlangignore should filter matching files."""
        (tmp_path / "config.yaml").write_text("system_prompt: You are helpful.")
        (tmp_path / "draft.md").write_text("You are a draft assistant.")
        (tmp_path / ".lintlangignore").write_text("draft.md\n")

        results = scan_directory(tmp_path)
        scanned_names = {Path(p).name for p in results}
        assert "config.yaml" in scanned_names
        assert "draft.md" not in scanned_names

    def test_lintlangignore_directory_line_filters_the_directory(self, tmp_path):
        """`charts/` is the everyday gitignore line; it used to match nothing."""
        (tmp_path / "config.yaml").write_text("system_prompt: You are helpful.")
        templates = tmp_path / "deploy" / "charts" / "app" / "templates"
        templates.mkdir(parents=True)
        (templates / "svc.yaml").write_text("metadata:\n  name: {{ .Release.Name }}\n{{- if .Values.x }}\n")
        (tmp_path / ".lintlangignore").write_text("charts/\n")

        results = scan_directory(tmp_path)
        assert {Path(p).name for p in results} == {"config.yaml"}


class TestGlobTranslation:
    """One shared glob translator backs `--exclude`, `.lintlangignore`, and
    `--discover` filtering, so its semantics are pinned directly."""

    @staticmethod
    def _matches(pattern: str, path: str) -> bool:
        compiled = _glob_to_regex(pattern)
        assert compiled is not None, pattern
        return bool(compiled.search(path))

    def test_double_star_prefix_matches_zero_directories(self):
        """`**/` means "zero or more directories". Sequential string
        replacement used to rewrite the fragment's own `?`, making the group
        mandatory, so a root-level file escaped the pattern."""
        assert self._matches("**/*.md", "a.md")
        assert self._matches("**/*.md", "docs/a.md")
        assert self._matches("**/*.md", "docs/deep/a.md")
        assert not self._matches("**/*.md", "a.txt")

    def test_patterns_are_anchored(self):
        """An unanchored search matched any path containing the pattern."""
        assert self._matches("docs/**", "docs/a.md")
        assert self._matches("docs/**", "docs/deep/a.md")
        assert not self._matches("docs/**", "notdocs/a.md")
        assert not self._matches("archive/**", "archive2/old.txt")
        assert not self._matches("*.md", "myfoo.md.bak")
        assert not self._matches("CHANGELOG.md", "CHANGELOG.md.bak")

    def test_slashless_patterns_still_match_at_any_depth(self):
        """gitignore semantics, and what existing `--exclude` callers rely on."""
        assert self._matches("CHANGELOG.md", "CHANGELOG.md")
        assert self._matches("CHANGELOG.md", "docs/CHANGELOG.md")
        assert self._matches("*.md", "docs/deep/a.md")
        assert self._matches("test_*", "test_config.yaml")

    def test_trailing_slash_names_a_directory_at_any_depth(self):
        assert self._matches("charts/", "charts/app/templates/svc.yaml")
        assert self._matches("charts/", "deploy/charts/values.yaml")
        assert not self._matches("charts/", "charts")
        assert not self._matches("charts/", "mycharts/values.yaml")
        assert self._matches("deploy/charts/", "deploy/charts/values.yaml")
        assert not self._matches("deploy/charts/", "other/deploy/charts/values.yaml")

    def test_leading_slash_anchors_to_the_scan_directory(self):
        assert self._matches("/charts/", "charts/values.yaml")
        assert not self._matches("/charts/", "deploy/charts/values.yaml")
        assert self._matches("/CHANGELOG.md", "CHANGELOG.md")
        assert not self._matches("/CHANGELOG.md", "docs/CHANGELOG.md")

    def test_a_bare_name_still_matches_only_a_file(self):
        """Unchanged: widening it would silently drop files existing configs scan."""
        assert not self._matches("charts", "charts/values.yaml")

    def test_single_star_does_not_cross_a_separator(self):
        assert self._matches("*/drop/*", "skills/drop/SKILL.md")
        assert not self._matches("*/drop/*", "skills/keep/SKILL.md")

    def test_filter_normalizes_windows_path_separators(self):
        compiled = _glob_to_regex("docs/**")
        assert compiled is not None

        assert _matches(
            PureWindowsPath("C:/repo/docs/agent.md"),
            PureWindowsPath("C:/repo"),
            [compiled],
        )

    def test_a_regex_metacharacter_is_translated_as_a_literal(self):
        """The name said the opposite of the assertion.

        The translator escapes every character it does not handle itself, so
        `[` — which alone is not a valid regex — becomes a literal rather than
        an unterminated character class, and compilation succeeds. The
        ``None`` return remains the contract if a compilation ever does fail.
        """
        compiled = _glob_to_regex("[")

        assert compiled is not None
        assert compiled.search("[") is not None
        assert compiled.search("a") is None


class TestHealthScore:
    """Legacy compute_health_score tests — kept for backward compat."""

    def test_no_findings_perfect_score(self):
        assert compute_health_score([]) == 100.0

    def test_critical_findings_low_score(self):
        findings = [
            Finding("H1", "Test", Severity.CRITICAL, "loc", "desc", "fix"),
            Finding("H2", "Test", Severity.CRITICAL, "loc", "desc", "fix"),
        ]
        score = compute_health_score(findings)
        assert score <= 80

    def test_info_findings_minimal_impact(self):
        findings = [
            Finding("H6", "Test", Severity.INFO, "loc", "desc", "fix"),
        ]
        score = compute_health_score(findings)
        assert score == 100  # INFO has 0 penalty

    def test_score_never_negative(self):
        findings = [Finding(f"H{i}", "Test", Severity.CRITICAL, "loc", "desc", "fix") for i in range(20)]
        score = compute_health_score(findings)
        assert score >= 0


def test_editor_bridge_declares_its_own_protocol():
    from lintlang.scanner import EDITOR_SCAN_PROTOCOL

    assert type(EDITOR_SCAN_PROTOCOL) is int and EDITOR_SCAN_PROTOCOL == 1
