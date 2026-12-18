"""Tests for the CLI interface."""

import json
import sys
from pathlib import Path

import pytest

from lintlang.cli import main
from lintlang.report import format_markdown, format_summary_table, format_terminal
from lintlang.scanner import input_error_result

SAMPLES_DIR = Path(__file__).parent.parent / "samples"


class TestCLI:
    def test_public_formatters_never_render_input_error_as_clean(self, tmp_path):
        result = input_error_result(tmp_path / "missing.yaml", "File not found")

        terminal = format_terminal(result)
        markdown = format_markdown(result)
        assert "ERROR" in terminal
        assert "Input error: File not found" in terminal
        assert "No structural issues found" not in terminal
        assert "**ERROR**" in markdown
        assert "**Input error:** File not found" in markdown
        assert "No structural issues found" not in markdown

        summary = format_summary_table({"one": result, "two": result}, elapsed=0.01)
        assert "0 of 2 inputs inspected in 0.01s" in summary
        assert "2 ERROR" in summary
        assert "0 FAIL" in summary
        assert "input error" in summary
        assert "clean" not in summary

    def test_scan_clean_config(self):
        exit_code = main(["scan", str(SAMPLES_DIR / "clean_config.yaml")])
        assert exit_code == 0

    def test_scan_bad_config(self):
        exit_code = main(["scan", str(SAMPLES_DIR / "bad_tool_descriptions.yaml")])
        assert exit_code == 0

    def test_scan_with_pattern_filter(self):
        exit_code = main(["scan", str(SAMPLES_DIR / "bad_tool_descriptions.yaml"), "--patterns", "H1"])
        assert exit_code == 0

    def test_scan_help_does_not_expose_embeddings(self, capsys):
        with pytest.raises(SystemExit) as exc_info:
            main(["scan", "--help"])

        assert exc_info.value.code == 0
        captured = capsys.readouterr()
        assert "--enable-embeddings" not in captured.out

    def test_removed_embedding_flag_is_rejected(self):
        with pytest.raises(SystemExit) as exc_info:
            main(
                [
                    "scan",
                    str(SAMPLES_DIR / "clean_config.yaml"),
                    "--enable-embeddings",
                ]
            )

        assert exc_info.value.code == 2

    def test_direct_python_file_inside_venv_is_scannable(self, tmp_path, capsys):
        py_file = tmp_path / ".venv" / "pipeline.py"
        py_file.parent.mkdir()
        py_file.write_text("CONFIDENCE_THRESHOLD = 0.75\n")

        exit_code = main(["scan", str(py_file), "--format", "json"])

        assert exit_code == 0
        captured = capsys.readouterr()
        [result] = json.loads(captured.out)
        assert result["file"] == str(py_file)
        assert any(finding["pattern_id"] == "P1" for finding in result["structural_findings"])

    def test_scan_json_format(self, capsys):
        exit_code = main(["scan", str(SAMPLES_DIR / "clean_config.yaml"), "--format", "json"])
        assert exit_code == 0
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        assert len(data) == 1
        assert "verdict" in data[0]
        assert "structural_findings" in data[0]
        # HERM data preserved under 'herm' key
        assert "herm" in data[0]
        assert "score" in data[0]["herm"]
        assert "dimensions" in data[0]["herm"]

    def test_scan_sarif_emits_sarif_2_1_0_document(self, capsys):
        exit_code = main(["scan", str(SAMPLES_DIR / "clean_config.yaml"), "--format", "sarif"])

        assert exit_code == 0
        captured = capsys.readouterr()
        document = json.loads(captured.out)
        assert document["version"] == "2.1.0"
        assert document["$schema"] == (
            "https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/"
            "schemas/sarif-schema-2.1.0.json"
        )
        assert len(document["runs"]) == 1

    def test_sarif_parser_error_does_not_expose_source_evidence_on_stderr(
        self,
        tmp_path,
        monkeypatch,
        capsys,
    ):
        monkeypatch.chdir(tmp_path)
        source = tmp_path / "agent.yaml"
        private_value = "PRIVATE_PROMPT_EVIDENCE"
        source.write_text(f"system_prompt: [{private_value}\n", encoding="utf-8")

        exit_code = main(["scan", str(source), "--format", "sarif"])

        assert exit_code == 1
        captured = capsys.readouterr()
        json.loads(captured.out)
        assert private_value not in captured.out
        assert private_value not in captured.err
        assert str(source) not in captured.err

    def test_sarif_relative_input_from_git_subdirectory_uses_repository_path(
        self,
        tmp_path,
        monkeypatch,
        capsys,
    ):
        repository = tmp_path / "repository"
        repository.mkdir()
        (repository / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
        configs = repository / "configs"
        configs.mkdir()
        (configs / "agent.yaml").write_text(
            "system_prompt: Keep trying until it works.\n",
            encoding="utf-8",
        )
        monkeypatch.chdir(configs)

        exit_code = main(["scan", "agent.yaml", "--format", "sarif"])

        assert exit_code == 0
        document = json.loads(capsys.readouterr().out)
        artifact_uris = {
            result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
            for result in document["runs"][0]["results"]
        }
        assert artifact_uris == {"configs/agent.yaml"}

    def test_sarif_shared_filters_apply_before_emission_and_verdict(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        source = tmp_path / "agent.yaml"
        source.write_text(
            "system_prompt: Keep trying until it works. Respond in JSON and Markdown.\n",
            encoding="utf-8",
        )

        exit_code = main(
            [
                "scan",
                str(source),
                "--format",
                "sarif",
                "--patterns",
                "H6",
                "--min-severity",
                "medium",
                "--no-suggestions",
                "--fail-on",
                "review",
            ]
        )

        assert exit_code == 1
        document = json.loads(capsys.readouterr().out)
        run = document["runs"][0]
        assert [rule["id"] for rule in run["tool"]["driver"]["rules"]] == ["H6"]
        assert {result["ruleId"] for result in run["results"]} == {"H6"}
        assert all(result["level"] == "warning" for result in run["results"])
        assert all("Suggested action:" not in result["message"]["text"] for result in run["results"])

    def test_sarif_preserves_legacy_fail_under_and_directory_exclude(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        source_dir = tmp_path / "configs"
        source_dir.mkdir()
        (source_dir / "clean.yaml").write_bytes((SAMPLES_DIR / "clean_config.yaml").read_bytes())
        (source_dir / "excluded.yaml").write_text(
            "system_prompt: Keep trying until it works.\n",
            encoding="utf-8",
        )

        exit_code = main(
            [
                "scan",
                str(source_dir),
                "--format",
                "sarif",
                "--exclude",
                "excluded.yaml",
                "--fail-under",
                "100",
            ]
        )

        assert exit_code == 1
        document = json.loads(capsys.readouterr().out)
        run = document["runs"][0]
        assert run["invocations"][0]["executionSuccessful"] is True
        assert run["results"] == []

    def test_sarif_rejects_out_of_root_source_without_absolute_path_leakage(
        self,
        tmp_path,
        monkeypatch,
        capsys,
    ):
        repository = tmp_path / "repository"
        repository.mkdir()
        (repository / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
        outside = tmp_path / "private" / "agent.yaml"
        outside.parent.mkdir()
        outside.write_text("system_prompt: Keep trying until it works.\n", encoding="utf-8")
        monkeypatch.chdir(repository)

        exit_code = main(["scan", str(outside), "--format", "sarif"])

        assert exit_code == 1
        captured = capsys.readouterr()
        assert str(tmp_path) not in captured.out
        run = json.loads(captured.out)["runs"][0]
        assert run["results"] == []
        assert run["invocations"][0]["executionSuccessful"] is False
        assert "inside the repository root" in captured.err

    def test_sarif_out_of_root_error_preserves_valid_in_root_findings(
        self,
        tmp_path,
        monkeypatch,
        capsys,
    ):
        repository = tmp_path / "repository"
        repository.mkdir()
        (repository / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
        inside = repository / "agent.yaml"
        inside.write_text("system_prompt: Keep trying until it works.\n", encoding="utf-8")
        outside = tmp_path / "private" / "agent.yaml"
        outside.parent.mkdir()
        outside.write_text("system_prompt: Respond in JSON and Markdown.\n", encoding="utf-8")
        monkeypatch.chdir(repository)

        exit_code = main(["scan", str(inside), str(outside), "--format", "sarif"])

        assert exit_code == 1
        captured = capsys.readouterr()
        assert str(tmp_path) not in captured.out
        run = json.loads(captured.out)["runs"][0]
        assert run["invocations"][0]["executionSuccessful"] is False
        assert run["results"]
        assert {
            result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
            for result in run["results"]
        } == {"agent.yaml"}

    @pytest.mark.parametrize("output_format", ["terminal", "markdown", "json", "sarif"])
    @pytest.mark.parametrize("fail_on", [None, "fail", "review"])
    @pytest.mark.parametrize(
        ("source_text", "expected"),
        [
            ("system_prompt: You are helpful.", {None: 0, "fail": 0, "review": 0}),
            ("system_prompt: Respond in JSON and Markdown.", {None: 0, "fail": 0, "review": 1}),
            ("system_prompt: Keep trying until it works.", {None: 0, "fail": 1, "review": 1}),
            (None, {None: 1, "fail": 1, "review": 1}),
        ],
    )
    def test_format_fail_on_and_verdict_exit_matrix(
        self,
        output_format,
        fail_on,
        source_text,
        expected,
        capsys,
        monkeypatch,
        tmp_path,
    ):
        monkeypatch.chdir(tmp_path)
        source = tmp_path / "agent.yaml"
        if source_text is not None:
            source.write_text(source_text, encoding="utf-8")
        args = ["scan", str(source), "--format", output_format]
        if fail_on is not None:
            args.extend(["--fail-on", fail_on])

        exit_code = main(args)

        assert exit_code == expected[fail_on]
        captured = capsys.readouterr()
        if output_format in {"json", "sarif"}:
            json.loads(captured.out)

    def test_scan_json_verdict_values(self, capsys):
        """Clean config should have PASS verdict in JSON."""
        main(["scan", str(SAMPLES_DIR / "clean_config.yaml"), "--format", "json"])
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        assert data[0]["verdict"] == "PASS"

    def test_scan_json_bad_config_verdict(self, capsys):
        """Bad config should have FAIL or REVIEW verdict."""
        main(["scan", str(SAMPLES_DIR / "bad_tool_descriptions.yaml"), "--format", "json"])
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        assert data[0]["verdict"] in ("FAIL", "REVIEW")

    def test_scan_markdown_format(self, capsys):
        exit_code = main(["scan", str(SAMPLES_DIR / "clean_config.yaml"), "--format", "markdown"])
        assert exit_code == 0
        captured = capsys.readouterr()
        assert "# Lintlang Report" in captured.out
        assert "Verdict:" in captured.out

    def test_scan_terminal_shows_verdict(self, capsys):
        """Terminal output should show verdict, not HERM score."""
        main(["scan", str(SAMPLES_DIR / "clean_config.yaml")])
        captured = capsys.readouterr()
        assert "PASS" in captured.out
        # HERM score should NOT appear in terminal output
        assert "HERM Score:" not in captured.out

    def test_terminal_explains_confidence_coverage_drivers(self, capsys):
        main(["scan", str(SAMPLES_DIR / "reference_document.txt")])
        output = capsys.readouterr().out
        assert "Confidence: LOW (65% coverage proxy; low <75%)" in output
        assert "Primary driver: Prompt-like framing was not detected" in output
        assert "(-25 percentage points)" in output
        assert "No user-input or untrusted-input boundary language was detected" in output
        assert "not a statistical probability" in output
        assert "HERM Score:" not in output

    def test_json_confidence_breakdown_matches_coverage_proxies(self, capsys):
        main(
            [
                "scan",
                str(SAMPLES_DIR / "reference_document.txt"),
                "--format",
                "json",
            ]
        )
        result = json.loads(capsys.readouterr().out)[0]
        breakdown = result["herm"]["confidence_breakdown"]
        assert breakdown["label"] == "low"
        assert breakdown["coverage_percent"] == 65
        assert breakdown["primary_driver"] == "prompt_like_framing"
        assert breakdown["confidence_thresholds"] == {
            "high_minimum_coverage": 0.9,
            "medium_minimum_coverage": 0.75,
        }
        assert [driver["id"] for driver in breakdown["drivers"]] == [
            "prompt_like_framing",
            "input_surface",
        ]

    def test_markdown_reports_confidence_guidance(self, capsys):
        main(
            [
                "scan",
                str(SAMPLES_DIR / "reference_document.txt"),
                "--format",
                "markdown",
            ]
        )
        output = capsys.readouterr().out
        assert "**Confidence:** low (65% coverage proxy; low <75%)" in output
        assert "**prompt_like_framing**" in output

    def test_scan_help_explains_confidence_output(self, capsys):
        with pytest.raises(SystemExit) as exc_info:
            main(["scan", "--help"])
        assert exc_info.value.code == 0
        output = capsys.readouterr().out
        assert "coverage proxies" in output
        assert "herm.confidence_breakdown" in output

    def test_scan_terminal_redirected_output_has_no_ansi(self, capsys, monkeypatch):
        monkeypatch.setattr(sys.stdout, "isatty", lambda: False)

        exit_code = main(["scan", str(SAMPLES_DIR / "clean_config.yaml")])

        assert exit_code == 0
        assert "\033[" not in capsys.readouterr().out

    def test_scan_terminal_honors_no_color(self, capsys, monkeypatch):
        monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
        monkeypatch.setenv("NO_COLOR", "1")

        exit_code = main(["scan", str(SAMPLES_DIR / "clean_config.yaml")])

        assert exit_code == 0
        output = capsys.readouterr().out
        assert "\033[" not in output
        assert "https://github.com/hermes-labs-ai/lintlang" in output

    def test_scan_terminal_multi_file_repo_pointer_is_emitted_once(self, capsys, monkeypatch):
        """Interactive multi-file scans should point to the repo once overall."""
        monkeypatch.setattr(sys.stdout, "isatty", lambda: True)

        exit_code = main(
            [
                "scan",
                str(SAMPLES_DIR / "clean_config.yaml"),
                str(SAMPLES_DIR / "bad_tool_descriptions.yaml"),
            ]
        )

        assert exit_code == 0
        captured = capsys.readouterr()
        pointer = "https://github.com/hermes-labs-ai/lintlang"
        assert captured.out.count(pointer) == 1
        assert captured.out.rfind(pointer) > captured.out.find("SUMMARY")

    @pytest.mark.parametrize(
        ("isatty", "no_color"),
        [(False, None), (True, "1")],
        ids=["redirected-stdout", "interactive-no-color"],
    )
    def test_scan_terminal_multi_file_summary_has_no_ansi(self, capsys, monkeypatch, isatty, no_color):
        """Multi-file SUMMARY tables stay free of color codes in CI and with NO_COLOR."""
        monkeypatch.setattr(sys.stdout, "isatty", lambda: isatty)
        if no_color is None:
            monkeypatch.delenv("NO_COLOR", raising=False)
        else:
            monkeypatch.setenv("NO_COLOR", no_color)

        exit_code = main(
            [
                "scan",
                str(SAMPLES_DIR / "clean_config.yaml"),
                str(SAMPLES_DIR / "bad_tool_descriptions.yaml"),
            ]
        )

        assert exit_code == 0
        output = capsys.readouterr().out
        summary = output[output.find("SUMMARY") :]
        assert "clean_config.yaml" in summary
        assert "bad_tool_descriptions.yaml" in summary
        assert "\033[" not in output

    def test_fail_on_fail_passes_clean(self):
        """Clean config should pass with --fail-on fail."""
        exit_code = main(["scan", str(SAMPLES_DIR / "clean_config.yaml"), "--fail-on", "fail"])
        assert exit_code == 0

    def test_fail_on_fail_catches_bad(self):
        """Bad config with CRITICAL findings should fail with --fail-on fail."""
        exit_code = main(["scan", str(SAMPLES_DIR / "bad_tool_descriptions.yaml"), "--fail-on", "fail"])
        assert exit_code == 1

    def test_fail_on_review_catches_medium(self):
        """Config with MEDIUM findings should fail with --fail-on review."""
        exit_code = main(["scan", str(SAMPLES_DIR / "bad_system_prompt.txt"), "--fail-on", "review"])
        assert exit_code == 1

    def test_legacy_fail_under_still_works(self):
        """Legacy --fail-under should still function."""
        exit_code = main(["scan", str(SAMPLES_DIR / "bad_agent_config.json"), "--fail-under", "99"])
        assert exit_code == 1

    def test_legacy_fail_under_passes(self):
        exit_code = main(["scan", str(SAMPLES_DIR / "clean_config.yaml"), "--fail-under", "80"])
        assert exit_code == 0

    @pytest.mark.parametrize(
        "value", ["nan", "NaN", "inf", "+inf", "-inf", "1e309", "-5", "-0.001", "100.001", "150", "abc", ""]
    )
    def test_fail_under_rejects_invalid_values_before_scanning(self, value, monkeypatch, capsys):
        def unexpected_scan(args):
            pytest.fail("Invalid threshold reached the scanner")

        monkeypatch.setattr("lintlang.cli._cmd_scan", unexpected_scan)
        with pytest.raises(SystemExit) as exc_info:
            main(["scan", str(SAMPLES_DIR / "clean_config.yaml"), f"--fail-under={value}"])
        assert exc_info.value.code == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "--fail-under" in captured.err
        assert "finite number between 0 and 100" in captured.err

    @pytest.mark.parametrize(
        ("value", "expected"),
        [("0", 0), ("-0.0", 0), ("80", 0), ("80.5", 0), ("8e1", 0), ("98", 0), ("98.001", 1), ("100", 1)],
    )
    def test_fail_under_preserves_valid_thresholds(self, value, expected):
        # The fixture scores 98: equality passes, while a higher threshold fails.
        assert main(["scan", str(SAMPLES_DIR / "clean_config.yaml"), "--fail-under", value]) == expected

    @pytest.mark.parametrize("value", ["0", "-0.0"])
    def test_fail_under_zero_keeps_gate_disabled(self, value):
        assert main(["scan", str(SAMPLES_DIR / "bad_agent_config.json"), "--fail-under", value]) == 0

    def test_patterns_command(self):
        exit_code = main(["patterns"])
        assert exit_code == 0

    def test_no_command_shows_help(self):
        exit_code = main([])
        assert exit_code == 0

    def test_multiple_files(self, capsys):
        exit_code = main(
            [
                "scan",
                str(SAMPLES_DIR / "clean_config.yaml"),
                str(SAMPLES_DIR / "bad_tool_descriptions.yaml"),
            ]
        )
        assert exit_code == 0
        assert "2 of 2 inputs inspected in " in capsys.readouterr().out

    def test_missing_file_returns_error(self):
        """CLI should return 1 when no files are successfully scanned."""
        exit_code = main(["scan", "/nonexistent/file.yaml"])
        assert exit_code == 1

    def test_directory_scan_with_no_matching_files_is_an_input_error(self, tmp_path, capsys):
        """A valid directory containing only non-prompt files (README, LICENSE)
        has zero scannable candidates. An invoked scan that inspected nothing
        proves no coverage, so it is an input error at the process boundary
        (previously: exit 0 with a bare stderr note). ``--allow-empty`` is the
        only opt-out; see TestEmptyScanIsNonzero.
        """
        (tmp_path / "README.md").write_text("# hi\n")
        (tmp_path / "LICENSE").write_text("MIT\n")

        exit_code = main(["scan", str(tmp_path)])

        assert exit_code == 1
        captured = capsys.readouterr()
        assert "Error: No files were inspected" in captured.err
        assert "--allow-empty" in captured.err

        assert main(["scan", str(tmp_path), "--allow-empty"]) == 0
        assert "Error:" not in capsys.readouterr().err

    def test_python_scan_with_only_python_excluded_patterns_warns(self, tmp_path, capsys):
        """A file with only a threshold gives H1 no tool definition to check."""
        python_file = tmp_path / "pipeline.py"
        python_file.write_text("CONFIDENCE_THRESHOLD = 0.75\n")

        exit_code = main(["scan", str(python_file), "--patterns", "H1", "--fail-on", "fail"])

        assert exit_code == 0
        captured = capsys.readouterr()
        assert "Warning" in captured.err
        assert "H1" in captured.err
        assert "do not apply to Python extraction mode" in captured.err

    def test_python_scan_with_applicable_pattern_does_not_warn(self, tmp_path, capsys):
        """The warning is specific to patterns scan_python_file() always
        skips — a pattern it actually runs (H2) must not trigger it."""
        python_file = tmp_path / "pipeline.py"
        python_file.write_text("CONFIDENCE_THRESHOLD = 0.75\n")

        exit_code = main(["scan", str(python_file), "--patterns", "H2"])

        assert exit_code == 0
        captured = capsys.readouterr()
        assert "do not apply to Python extraction mode" not in captured.err

    def test_non_python_scan_with_excluded_patterns_does_not_warn(self, capsys):
        """The warning only fires for .py inputs — H1/H3/H7 are the normal,
        fully-applicable detectors for YAML/JSON/text config files."""
        exit_code = main(["scan", str(SAMPLES_DIR / "bad_tool_descriptions.yaml"), "--patterns", "H1"])

        assert exit_code == 0
        captured = capsys.readouterr()
        assert "do not apply to Python extraction mode" not in captured.err

    def test_fail_on_with_missing_file(self):
        """CLI should not silently pass when all files are missing."""
        exit_code = main(["scan", "/nonexistent/file.yaml", "--fail-on", "fail"])
        assert exit_code == 1

    def test_fail_on_with_valid_and_missing_file_is_input_error(self, tmp_path, capsys):
        """A valid input must not mask an explicitly requested missing input."""
        valid = tmp_path / "valid.yaml"
        valid.write_text("system_prompt: You are helpful.")
        missing = tmp_path / "missing.yaml"

        exit_code = main(
            [
                "scan",
                str(valid),
                str(missing),
                "--format",
                "json",
                "--fail-on",
                "fail",
            ]
        )

        assert exit_code == 1
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        by_file = {item["file"]: item for item in data}
        assert by_file[str(valid)]["verdict"] == "PASS"
        assert by_file[str(valid)]["input_error"] is None
        assert by_file[str(missing)]["verdict"] == "ERROR"
        assert by_file[str(missing)]["input_error"] == "File not found"
        assert f"Input error: {missing}: File not found" in captured.err

    def test_terminal_reports_and_counts_inspected_skipped_and_missing_inputs(self, tmp_path, capsys):
        valid = tmp_path / "valid.yaml"
        valid.write_text("system_prompt: You are helpful.")
        review = tmp_path / "review.yaml"
        review.write_text("system_prompt: Respond in JSON and Markdown.")
        fail = tmp_path / "fail.yaml"
        fail.write_text("system_prompt: Keep trying until it works.")
        skipped = tmp_path / "skipped.yaml"
        skipped.write_text("settings: {}")
        missing = tmp_path / "missing.yaml"

        exit_code = main(["scan", str(valid), str(review), str(fail), str(skipped), str(missing)])

        assert exit_code == 1
        captured = capsys.readouterr()
        summary = captured.out.rsplit("SUMMARY", 1)[1]
        for path in (valid, review, fail, skipped, missing):
            assert str(path) in summary
        assert "3 of 5 inputs inspected in " in summary
        for verdict in ("PASS", "REV", "FAIL", "SKIP", "ERROR"):
            assert f"1 {verdict}" in summary
        assert "Input error" in captured.err

    def test_fail_on_with_directory_parse_error_is_input_error(self, tmp_path, capsys):
        """A malformed supported file found in a directory must fail closed."""
        (tmp_path / "valid.yaml").write_text("system_prompt: You are helpful.")
        malformed = tmp_path / "broken.json"
        malformed.write_text('{"system_prompt": "unterminated"')

        exit_code = main(
            [
                "scan",
                str(tmp_path),
                "--format",
                "json",
                "--fail-on",
                "fail",
            ]
        )

        assert exit_code == 1
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        by_file = {item["file"]: item for item in data}
        assert by_file[str(malformed)]["verdict"] == "ERROR"
        assert "Failed to parse" in by_file[str(malformed)]["input_error"]
        assert by_file[str(malformed)]["structural_findings"] == []
        assert by_file[str(malformed)]["herm"] is None
        assert f"Input error: {malformed}: Failed to parse" in captured.err

    def test_directory_parse_error_without_fail_on_does_not_abort_scan(self, tmp_path, capsys):
        """Without a --fail-on gate, one malformed file swept in by a directory
        scan is reported on that file and the rest of the scan still counts."""
        valid = tmp_path / "valid.yaml"
        valid.write_text("system_prompt: You are helpful.")
        malformed = tmp_path / "broken.json"
        malformed.write_text('{"system_prompt": "unterminated"')

        exit_code = main(["scan", str(tmp_path), "--format", "json"])

        assert exit_code == 0
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        by_file = {item["file"]: item for item in data}
        assert by_file[str(valid)]["verdict"] == "PASS"
        assert by_file[str(valid)]["input_error"] is None
        assert by_file[str(malformed)]["verdict"] == "ERROR"
        assert "Failed to parse" in by_file[str(malformed)]["input_error"]
        assert f"Input error: {malformed}: Failed to parse" in captured.err

    def test_directory_parse_error_terminal_without_fail_on_exits_zero(self, tmp_path, capsys):
        (tmp_path / "valid.yaml").write_text("system_prompt: You are helpful.")
        malformed = tmp_path / "broken.json"
        malformed.write_text('{"system_prompt": "unterminated"')

        exit_code = main(["scan", str(tmp_path)])

        assert exit_code == 0
        captured = capsys.readouterr()
        assert "1 ERROR" in captured.out
        assert "Input error" in captured.err

    def test_directory_with_only_unparseable_files_still_fails(self, tmp_path, capsys):
        """A directory scan that could not read a single file is not a pass,
        gate or no gate: nothing was inspected."""
        (tmp_path / "broken.json").write_text('{"system_prompt": "unterminated"')

        exit_code = main(["scan", str(tmp_path), "--format", "json"])

        assert exit_code == 1

    def test_discovered_parse_error_without_fail_on_does_not_abort_scan(self, tmp_path, capsys):
        """Files --discover sweeps in get the same tolerance as directory
        scans: a malformed discovered config is an ERROR on that file only."""
        (tmp_path / "CLAUDE.md").write_text("You are a helpful assistant.\n")
        malformed = tmp_path / "agent.json"
        malformed.write_text('{"system_prompt": "unterminated"')

        exit_code = main(["scan", "--discover", str(tmp_path), "--format", "json"])

        assert exit_code == 0
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        by_file = {item["file"]: item for item in data}
        assert by_file[str(malformed)]["verdict"] == "ERROR"
        assert "Failed to parse" in by_file[str(malformed)]["input_error"]

    def test_directory_parse_error_blocks_baseline_write(self, tmp_path, capsys):
        """A baseline must never silently omit a file the scan could not read."""
        (tmp_path / "valid.yaml").write_text("system_prompt: You are helpful.")
        (tmp_path / "broken.json").write_text('{"system_prompt": "unterminated"')
        baseline = tmp_path / "baseline.json"

        exit_code = main(["scan", str(tmp_path), "--write-baseline", str(baseline)])

        assert exit_code == 1
        assert not baseline.exists()

    def test_named_parse_error_remains_fatal_when_named_before_its_directory(self, tmp_path, capsys):
        """Naming a malformed file explicitly keeps its input error fatal even
        when a directory input also sweeps that same file in."""
        valid = tmp_path / "valid.yaml"
        valid.write_text("system_prompt: You are helpful.")
        malformed = tmp_path / "broken.json"
        malformed.write_text('{"system_prompt": "unterminated"')

        exit_code = main(["scan", str(malformed), str(tmp_path), "--format", "json"])

        assert exit_code == 1
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        by_file = {item["file"]: item for item in data}
        assert by_file[str(valid)]["verdict"] == "PASS"
        assert by_file[str(malformed)]["verdict"] == "ERROR"
        assert "Failed to parse" in by_file[str(malformed)]["input_error"]

    def test_named_parse_error_remains_fatal_when_named_after_its_directory(self, tmp_path, capsys):
        """Argument order must not change an explicitly named file's status:
        naming it after its directory still keeps its input error fatal."""
        valid = tmp_path / "valid.yaml"
        valid.write_text("system_prompt: You are helpful.")
        malformed = tmp_path / "broken.json"
        malformed.write_text('{"system_prompt": "unterminated"')

        exit_code = main(["scan", str(tmp_path), str(malformed), "--format", "json"])

        assert exit_code == 1
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        by_file = {item["file"]: item for item in data}
        assert by_file[str(valid)]["verdict"] == "PASS"
        assert by_file[str(malformed)]["verdict"] == "ERROR"
        assert "Failed to parse" in by_file[str(malformed)]["input_error"]

    def test_min_severity_filter(self, capsys):
        exit_code = main(
            [
                "scan",
                str(SAMPLES_DIR / "bad_system_prompt.txt"),
                "--min-severity",
                "high",
                "--format",
                "json",
            ]
        )
        assert exit_code == 0
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        for result in data:
            # Structural findings should only be high or critical
            for finding in result["structural_findings"]:
                assert finding["severity"] in ("critical", "high")

    def test_json_output_structure(self, capsys):
        """JSON output should have verdict + structural_findings + herm."""
        exit_code = main(["scan", str(SAMPLES_DIR / "bad_tool_descriptions.yaml"), "--format", "json"])
        assert exit_code == 0
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        result = data[0]
        assert "verdict" in result
        assert "structural_findings" in result
        assert "herm" in result
        assert "score" in result["herm"]
        assert "dimensions" in result["herm"]
        assert "signal_counts" in result["herm"]
        assert "coverage" in result["herm"]
        assert "confidence" in result["herm"]


class TestRepositoryDiscovery:
    """`--discover` is an opt-in repository mode over recognized instruction
    surfaces. Explicit inputs stay canonical and generic directory scanning
    keeps its broad extension sweep."""

    @staticmethod
    def _repository(root: Path) -> None:
        (root / "AGENTS.md").write_text("You are an agent. Follow the steps.\n", encoding="utf-8")
        (root / "README.md").write_text("# Readme\n", encoding="utf-8")
        (root / "docs").mkdir()
        (root / "docs" / "notes.md").write_text("Some prose about the project.\n", encoding="utf-8")
        skill = root / "skills" / "audit"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("Audit the config carefully.\n", encoding="utf-8")

    def test_discover_selects_only_recognized_instruction_files(self, tmp_path, monkeypatch, capsys):
        self._repository(tmp_path)
        monkeypatch.chdir(tmp_path)

        exit_code = main(["scan", "--discover", "--format", "json"])

        assert exit_code == 0
        data = json.loads(capsys.readouterr().out)
        assert sorted(Path(item["file"]).name for item in data) == ["AGENTS.md", "SKILL.md"]

    def test_discover_accepts_an_explicit_root(self, tmp_path, capsys):
        self._repository(tmp_path)

        exit_code = main(["scan", "--discover", str(tmp_path), "--format", "json"])

        assert exit_code == 0
        data = json.loads(capsys.readouterr().out)
        assert sorted(Path(item["file"]).name for item in data) == ["AGENTS.md", "SKILL.md"]

    @pytest.mark.parametrize("has_sibling", [False, True])
    def test_discover_scans_codex_overrides_and_checks_subsequent_edits(
        self, tmp_path, monkeypatch, capsys, has_sibling
    ):
        monkeypatch.chdir(tmp_path)
        override = Path("packages/payments/AGENTS.override.md")
        override.parent.mkdir(parents=True)
        sibling = override.with_name("AGENTS.md")
        if has_sibling:
            sibling.write_text("Respond in JSON.\n", encoding="utf-8")
        override.write_text("Respond in JSON.\nRespond in Markdown.\n", encoding="utf-8")
        argv = ["scan", "--discover", ".", "--fail-on", "review", "--format", "json"]

        assert main(argv) == 1
        rows = {Path(row["file"]): row for row in json.loads(capsys.readouterr().out)}
        assert set(rows) == ({override, sibling} if has_sibling else {override})
        assert rows[override]["verdict"] == "REVIEW"
        assert {finding["code"] for finding in rows[override]["structural_findings"]} == {"H6"}
        if has_sibling:
            assert rows[sibling]["verdict"] == "PASS"

        override.write_text("Respond in JSON.\n", encoding="utf-8")
        assert main(argv) == 0
        repaired = {Path(row["file"]): row for row in json.loads(capsys.readouterr().out)}
        assert repaired[override]["verdict"] == "PASS"

    def test_discover_scans_only_lowercase_markdown_in_kiro_steering(self, tmp_path, monkeypatch, capsys):
        steering = [".kiro/steering/review.md", ".kiro/steering/team/style.md"]
        controls = [
            ".kiro/specs/notes.md",
            ".kiro/steering/style.MD",
            ".kiro/steering/style.txt",
            ".kiro/steering/.md",
            "docs/steering/team.md",
        ]
        for name in steering + controls:
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("---\ninclusion: manual\n---\nSummarize each change in one sentence.\n", encoding="utf-8")
        monkeypatch.chdir(tmp_path)

        assert main(["scan", "--discover", ".", "--format", "json"]) == 0
        discovered = json.loads(capsys.readouterr().out)
        assert [row["file"] for row in discovered] == [str(Path(name)) for name in steering]

        assert main(["scan", *steering, "--format", "json"]) == 0
        assert json.loads(capsys.readouterr().out) == discovered

    def test_discover_claude_agents_keeps_explicit_findings_and_respects_filters(
        self, tmp_path, monkeypatch, capsys
    ):
        from lintlang import instructions

        selected = [".claude/agents/reviewer.md", "packages/app/.claude/agents/team/auditor.md"]
        ignored = [
            ".claude/agents/ignored.md",
            ".claude/agents/excluded.md",
            ".claude/agents/node_modules/vendored.md",
            ".claude/agents/uppercase.MD",
            ".claude/commands/setup.md",
        ]
        for filename in selected + ignored:
            path = tmp_path / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                f"---\nname: {path.stem}\ndescription: >-\n  Review code.\n---\n"
                "Retry forever until the check passes.\n",
                encoding="utf-8",
            )

        team = tmp_path / ".claude" / "agents"
        (team / "symlink.md").symlink_to(tmp_path / selected[0])
        (team / "excluded-link.md").symlink_to(tmp_path / selected[0])
        (team / "linked-team").symlink_to((tmp_path / selected[1]).parent, target_is_directory=True)
        (tmp_path / ".lintlangignore").write_text(".claude/agents/ignored.md\n", encoding="utf-8")
        monkeypatch.chdir(tmp_path)

        read_paths = []
        read_file_text = instructions.read_file_text

        def record_read(path):
            read_paths.append(path.as_posix())
            return read_file_text(path)

        monkeypatch.setattr(instructions, "read_file_text", record_read)
        assert main([
            "scan", "--discover", "--exclude", ".claude/agents/excluded*.md", "--format", "json"
        ]) == 0
        captured = capsys.readouterr()
        discovered = json.loads(captured.out)
        assert [row["file"] for row in discovered] == [str(Path(name)) for name in selected]
        assert read_paths == selected
        assert "symlink.md: it is a symlink" in captured.err
        assert "excluded-link.md" not in captured.err
        assert "linked-team" not in captured.err

        assert main(["scan", *selected, "--format", "json"]) == 0
        assert json.loads(capsys.readouterr().out) == discovered

    @pytest.mark.parametrize("filename", ["retry.md", ".md"])
    def test_discover_claude_rules_checks_nested_paths_and_later_edits(self, tmp_path, monkeypatch, capsys, filename):
        global_rule = tmp_path / ".claude/rules/README.md"
        scoped_rule = tmp_path / "packages/web/.claude/rules/verification" / filename
        notes = tmp_path / ".claude/notes/retry.md"
        for path in (global_rule, scoped_rule, notes):
            path.parent.mkdir(parents=True, exist_ok=True)
        global_rule.write_text("Report the outcome of the test.\n", encoding="utf-8")
        header = "---\npaths: ['src/**/*.py']\n---\n"
        scoped_rule.write_text(header + "Retry until success.\n", encoding="utf-8")
        notes.write_text("Retry until success.\n", encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        args = ["scan", "--discover", "--fail-on", "fail", "--format", "json"]

        assert main(args) == 1
        clean, broken = json.loads(capsys.readouterr().out)
        assert Path(clean["file"]) == global_rule.relative_to(tmp_path)
        assert Path(broken["file"]) == scoped_rule.relative_to(tmp_path)
        (finding,) = broken["structural_findings"]
        assert (finding["pattern_id"], finding["line"]) == ("H2", 4)

        assert main(["scan", "--discover", ".claude/rules/../..", "--fail-on", "fail", "--format", "json"]) == 1
        through_parent = json.loads(capsys.readouterr().out)
        assert {Path(row["file"]).resolve() for row in through_parent} == {
            global_rule.resolve(), scoped_rule.resolve()
        }

        monkeypatch.chdir(scoped_rule.parent)
        assert main(args) == 1
        (relative,) = json.loads(capsys.readouterr().out)
        assert relative == {**broken, "file": scoped_rule.name}
        assert main(["scan", scoped_rule.name, "--fail-on", "fail", "--format", "json"]) == 1
        assert json.loads(capsys.readouterr().out) == [relative]

        scoped_rule.write_text(header + "Retry at most three times. Report any remaining error.\n", encoding="utf-8")
        assert main(args) == 0
        (repaired,) = json.loads(capsys.readouterr().out)
        assert repaired["verdict"] == "PASS"

    def test_discover_copilot_project_agents_and_check_subsequent_edits(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        plain = Path(".github/agents/planner.md")
        nested = Path(".github/agents/reviews/team/reviewer.agent.md")
        unrelated = Path(".github/archive/reviewer.agent.md")
        hidden = Path(".github/agents/reviews/.scratch/reviewer.agent.md")
        profile = "---\ndescription: Use when the user requests a change review.\n---\n"
        for path, body in (
            (plain, "Report findings once.\n"),
            (nested, "Retry until success.\n"),
            (unrelated, "Retry until success.\n"),
            (hidden, "Retry until success.\n"),
        ):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(profile + body, encoding="utf-8")
        flags = ["--fail-on", "fail", "--format", "json"]

        assert main(["scan", "--discover", *flags]) == 1
        ok, broken = json.loads(capsys.readouterr().out)
        assert Path(ok["file"]) == plain
        assert ok["verdict"] == "PASS"
        assert Path(broken["file"]) == nested
        assert broken["inspected"]["agent_description"] == 1
        (finding,) = broken["structural_findings"]
        assert (finding["code"], finding["line"]) == ("H2", 4)

        monkeypatch.chdir(nested.parent)
        assert main(["scan", nested.name, *flags]) == 1
        assert json.loads(capsys.readouterr().out) == [{**broken, "file": nested.name}]
        Path(nested.name).write_text(profile + "Retry at most twice, then report the error.\n", encoding="utf-8")
        assert main(["scan", "--discover", *flags]) == 0
        (repaired,) = json.loads(capsys.readouterr().out)
        assert repaired["verdict"] == "PASS"

    def test_discover_copilot_profiles_in_groups_with_build_directory_names(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        profile = Path(".github/agents/build/dist/reviewer.agent.md")
        for path in (profile, Path("build/reviewer.agent.md"), Path(".github/agents/build/mcp.json")):
            path.parent.mkdir(parents=True, exist_ok=True)
        text = "---\ndescription: Use when reviewing a build.\n---\nRetry until success.\n"
        profile.write_text(text, encoding="utf-8")
        Path("build/reviewer.agent.md").write_text(text, encoding="utf-8")
        Path(".github/agents/build/mcp.json").write_text("{}", encoding="utf-8")
        args = ["scan", "--discover", "--fail-on", "fail", "--format", "json"]

        assert main(args) == 1
        (found,) = json.loads(capsys.readouterr().out)
        assert Path(found["file"]) == profile
        assert [finding["code"] for finding in found["structural_findings"]] == ["H2"]

        assert main([*args, "--exclude", ".github/agents/build/**"]) == 1
        (empty,) = json.loads(capsys.readouterr().out)
        assert empty["verdict"] == "ERROR"

    @pytest.mark.parametrize("root", [".", "team"])
    def test_discover_claude_agents_from_relative_agent_roots(self, root, monkeypatch, capsys):
        fixture = Path(__file__).resolve().parents[1] / "samples" / "discovery" / ".claude" / "agents"
        monkeypatch.chdir(fixture)

        assert main(["scan", "--discover", root, "--format", "json"]) == 0
        assert [row["file"] for row in json.loads(capsys.readouterr().out)] == [str(Path("team/reviewer.md"))]

    @pytest.mark.parametrize("direct_name", ["reviewer.md", "AGENTS.md"])
    def test_claude_agent_discovery_preserves_direct_child_metadata_across_cwd(
        self, direct_name, tmp_path, monkeypatch, capsys
    ):
        agents = tmp_path / ".claude" / "agents"
        nested = agents / "team"
        nested.mkdir(parents=True)
        (tmp_path / ".git").mkdir()
        definition = (
            "---\nname: reviewer\ndescription: Review\n---\n"
            "If the task fails, keep trying until it succeeds.\n"
        )
        (agents / direct_name).write_text(definition, encoding="utf-8")
        (nested / "reviewer.md").write_text(definition, encoding="utf-8")
        monkeypatch.chdir(tmp_path)

        assert main(["scan", "--discover", ".", "--format", "json"]) == 0
        from_root = json.loads(capsys.readouterr().out)
        direct, nested_agent = from_root
        selection_finding = next(f for f in direct["structural_findings"] if f["code"] == "H1.2")
        assert selection_finding["line"] == 3
        assert any(f["pattern_id"] == "H2" for f in nested_agent["structural_findings"])
        assert not any(f["code"] == "H1.2" for f in nested_agent["structural_findings"])

        monkeypatch.chdir(agents)
        assert main(["scan", "--discover", ".", "--format", "json"]) == 0
        from_agents = json.loads(capsys.readouterr().out)
        assert [row["file"] for row in from_agents] == [direct_name, str(Path("team/reviewer.md"))]
        for original, relative in zip(from_root, from_agents, strict=True):
            assert relative == {**original, "file": relative["file"]}

        assert main(["scan", "--discover", ".", "--format", "sarif"]) == 0
        sarif = json.loads(capsys.readouterr().out)
        location = next(row for row in sarif["runs"][0]["results"] if row["ruleId"] == "H1.2")
        physical = location["locations"][0]["physicalLocation"]
        assert physical["artifactLocation"]["uri"] == f".claude/agents/{direct_name}"
        assert physical["region"]["startLine"] == 3

        assert main(["scan", direct_name, "--format", "json"]) == 0
        (explicit,) = json.loads(capsys.readouterr().out)
        assert not any(f["code"] == "H1.2" for f in explicit["structural_findings"])
        assert main(["scan", direct_name, "--discover", ".", "--format", "json"]) == 0
        assert json.loads(capsys.readouterr().out) == [explicit, from_agents[1]]

    @pytest.mark.parametrize("read_error", ["permission", "encoding"])
    def test_discover_claude_agent_read_errors_are_reported(self, read_error, tmp_path, monkeypatch, capsys):
        agents = tmp_path / ".claude" / "agents" / "team"
        agents.mkdir(parents=True)
        valid = agents / "valid.md"
        valid.write_text(
            "---\nname: reviewer\ndescription: Review one patch.\n---\nReport file and line for every finding.\n",
            encoding="utf-8",
        )
        unreadable = agents / "unreadable.md"
        unreadable.write_bytes(b"\xff")
        if read_error == "permission":
            read_bytes = Path.read_bytes

            def read_file(path):
                if path == unreadable:
                    raise PermissionError("fixture read blocked")
                return read_bytes(path)

            monkeypatch.setattr(Path, "read_bytes", read_file)

        assert main(["scan", "--discover", str(tmp_path), "--format", "json"]) == 0
        by_file = {row["file"]: row for row in json.loads(capsys.readouterr().out)}
        assert by_file[str(valid)]["verdict"] == "PASS"
        assert by_file[str(unreadable)]["verdict"] == "ERROR"
        expected = "fixture read blocked" if read_error == "permission" else "valid UTF-8"
        assert expected in by_file[str(unreadable)]["input_error"]
        assert main(["scan", "--discover", str(tmp_path), "--fail-on", "fail", "--format", "json"]) == 1

    def test_generic_directory_scan_is_unchanged_by_discovery(self, tmp_path, capsys):
        """A plain directory argument keeps the broad extension sweep: it still
        inspects docs/notes.md, which discovery deliberately never selects."""
        self._repository(tmp_path)

        exit_code = main(["scan", str(tmp_path), "--format", "json"])

        assert exit_code == 0
        data = json.loads(capsys.readouterr().out)
        names = sorted(Path(item["file"]).name for item in data)
        assert names == ["AGENTS.md", "SKILL.md", "notes.md"]

    def test_discover_unions_and_dedupes_with_explicit_files(self, tmp_path, monkeypatch, capsys):
        self._repository(tmp_path)
        monkeypatch.chdir(tmp_path)

        exit_code = main(["scan", "AGENTS.md", "docs/notes.md", "--discover", "--format", "json"])

        assert exit_code == 0
        data = json.loads(capsys.readouterr().out)
        files = [item["file"] for item in data]
        assert files.count("AGENTS.md") == 1
        assert sorted(Path(f).name for f in files) == ["AGENTS.md", "SKILL.md", "notes.md"]

    def test_discover_names_the_instruction_symlinks_it_skipped(self, tmp_path, capsys):
        """Discovery does not follow symlinks, and it must not hide that.

        A recognized instruction file that is a symlink is a coverage gap: it
        is not scanned, and nothing in the scan output says so. The scan
        continues and stays exit 0; only the gap is named, on stderr.
        """
        self._repository(tmp_path)
        (tmp_path / "CLAUDE.md").symlink_to(tmp_path / "AGENTS.md")
        (tmp_path / "LICENSE.md").symlink_to(tmp_path / "README.md")

        exit_code = main(["scan", "--discover", str(tmp_path), "--format", "json"])

        assert exit_code == 0
        captured = capsys.readouterr()
        assert sorted(Path(item["file"]).name for item in json.loads(captured.out)) == ["AGENTS.md", "SKILL.md"]
        assert "CLAUDE.md: it is a symlink" in captured.err
        assert "does not follow symlinks" in captured.err
        # An unrecognized symlink was never a discovery target, so it is not a gap.
        assert "LICENSE.md" not in captured.err

    def test_discover_is_silent_when_no_instruction_symlink_was_skipped(self, tmp_path, capsys):
        self._repository(tmp_path)

        assert main(["scan", "--discover", str(tmp_path), "--format", "json"]) == 0
        assert "symlink" not in capsys.readouterr().err

    def test_discover_symlink_notice_honours_exclude_globs(self, tmp_path, capsys):
        """An excluded path is not a coverage gap: the caller said so."""
        self._repository(tmp_path)
        (tmp_path / "docs" / "CLAUDE.md").symlink_to(tmp_path / "AGENTS.md")

        exit_code = main(["scan", "--discover", str(tmp_path), "--exclude", "docs/**", "--format", "json"])

        assert exit_code == 0
        assert "symlink" not in capsys.readouterr().err

    def test_discover_root_must_exist(self, tmp_path, capsys):
        exit_code = main(["scan", "--discover", str(tmp_path / "absent")])

        assert exit_code == 1
        assert "Error:" in capsys.readouterr().err

    def test_discover_scans_a_directory_holding_only_an_mcp_config(self, tmp_path, capsys):
        """WP4: before this, `--discover` on such a directory reported
        'matched no eligible input' and scanned nothing."""
        config = {
            "mcpServers": {
                "weather": {
                    "tools": [
                        {
                            "name": "get_weather",
                            "description": "Get the current weather for a city.",
                            "inputSchema": {
                                "type": "object",
                                "properties": {"city": {"type": "string"}},
                                "required": ["city"],
                            },
                        }
                    ]
                }
            }
        }
        (tmp_path / "mcp.json").write_text(json.dumps(config), encoding="utf-8")

        exit_code = main(["scan", "--discover", str(tmp_path), "--format", "json"])

        assert exit_code == 0
        data = json.loads(capsys.readouterr().out)
        assert [Path(item["file"]).name for item in data] == ["mcp.json"]
        assert "verdict" in data[0]

    def test_discover_scans_cursor_rules_kept_outside_cursor_rules(self, tmp_path, capsys):
        """WP2: rule collections keep `.mdc` files under roots such as
        `rules/`; discovery finds and scans them there too."""
        rules = tmp_path / "rules"
        rules.mkdir()
        (rules / "style.mdc").write_text("You are an agent. Follow the steps.\n", encoding="utf-8")
        (rules / "review.mdc").write_text("You are an agent. Follow the steps.\n", encoding="utf-8")
        (rules / "notes.md").write_text("Some prose about the project.\n", encoding="utf-8")

        exit_code = main(["scan", "--discover", str(tmp_path), "--format", "json"])

        assert exit_code == 0
        data = json.loads(capsys.readouterr().out)
        assert sorted(Path(item["file"]).name for item in data) == ["review.mdc", "style.mdc"]

    def test_discover_with_no_recognized_files_is_an_empty_scan_error(self, tmp_path, capsys):
        (tmp_path / "README.md").write_text("# Readme\n", encoding="utf-8")

        exit_code = main(["scan", "--discover", str(tmp_path)])

        assert exit_code == 1
        assert "No files were inspected" in capsys.readouterr().err

    def test_scan_without_files_or_discover_fails_clearly(self, capsys):
        exit_code = main(["scan"])

        assert exit_code != 0
        captured = capsys.readouterr()
        assert "Error:" in captured.err
        assert "--discover" in captured.err

    def test_discover_root_that_is_a_file_explains_the_spelling(self, tmp_path, capsys):
        """`--discover` takes an optional ROOT, so `scan --discover FILE` reads
        FILE as that root. Say so rather than reporting a bare type error."""
        target = tmp_path / "AGENTS.md"
        target.write_text("You are an agent.\n", encoding="utf-8")

        exit_code = main(["scan", "--discover", str(target)])

        assert exit_code == 1
        captured = capsys.readouterr()
        assert "not a directory" in captured.err
        assert "scan FILE --discover" in captured.err

    def test_discover_honours_exclude_globs(self, tmp_path, monkeypatch, capsys):
        """Discovery is an input source, not a separate filtering contract: a
        repository that keeps deliberately broken instruction fixtures must be
        able to keep them out of its own repository-mode gate."""
        self._repository(tmp_path)
        fixtures = tmp_path / "tests" / "fixtures"
        fixtures.mkdir(parents=True)
        (fixtures / "AGENTS.md").write_text("Loop over the queue indefinitely.\n", encoding="utf-8")
        monkeypatch.chdir(tmp_path)

        exit_code = main(["scan", "--discover", "--exclude", "tests/**", "--format", "json"])

        assert exit_code == 0
        data = json.loads(capsys.readouterr().out)
        assert all("fixtures" not in item["file"] for item in data)
        assert sorted(Path(item["file"]).name for item in data) == ["AGENTS.md", "SKILL.md"]

    @pytest.mark.parametrize("scan_root", [["--discover", "."], ["."]], ids=["discovery", "directory"])
    def test_scan_accumulates_repeated_exclude_globs(self, tmp_path, monkeypatch, capsys, scan_root):
        self._repository(tmp_path)
        (tmp_path / "docs" / "AGENTS.md").write_text("Follow the steps.\n", encoding="utf-8")
        monkeypatch.chdir(tmp_path)

        exit_code = main(["scan", *scan_root, "--exclude", "docs/*", "--exclude", "skills/**", "--format", "json"])

        assert exit_code == 0
        assert [item["file"] for item in json.loads(capsys.readouterr().out)] == ["AGENTS.md"]

    def test_discover_honours_lintlangignore(self, tmp_path, monkeypatch, capsys):
        self._repository(tmp_path)
        vendored = tmp_path / "vendor" / "pkg"
        vendored.mkdir(parents=True)
        (vendored / "AGENTS.md").write_text("Loop over the queue indefinitely.\n", encoding="utf-8")
        (tmp_path / ".lintlangignore").write_text("vendor/**\n", encoding="utf-8")
        monkeypatch.chdir(tmp_path)

        exit_code = main(["scan", "--discover", "--format", "json"])

        assert exit_code == 0
        data = json.loads(capsys.readouterr().out)
        assert all("vendor" not in item["file"] for item in data)

    def test_discover_is_rejected_together_with_stdin(self, tmp_path, capsys):
        """One invocation, one unambiguous source of files. A union would have
        to define what happens when the virtual stdin path and a discovered
        path name the same document; rejecting is the smaller contract."""
        self._repository(tmp_path)

        exit_code = main(["scan", "-", "--stdin-filename", "AGENTS.md", "--discover", str(tmp_path)])

        assert exit_code == 2
        assert "cannot be combined with --discover" in capsys.readouterr().err


class TestEmptyScanIsNonzero:
    """An invoked scan that inspects zero files is an input/coverage error at
    every boundary: terminal, JSON, SARIF, and process status."""

    def test_directory_scan_with_no_matching_files_is_an_error(self, tmp_path, capsys):
        (tmp_path / "README.md").write_text("# hi\n", encoding="utf-8")
        (tmp_path / "LICENSE").write_text("MIT\n", encoding="utf-8")

        exit_code = main(["scan", str(tmp_path)])

        assert exit_code == 1
        captured = capsys.readouterr()
        assert "Error: No files were inspected" in captured.err
        assert "--allow-empty" in captured.err

    def test_empty_scan_json_reports_the_error(self, tmp_path, capsys):
        (tmp_path / "README.md").write_text("# hi\n", encoding="utf-8")

        exit_code = main(["scan", str(tmp_path), "--format", "json"])

        assert exit_code == 1
        data = json.loads(capsys.readouterr().out)
        assert len(data) == 1
        assert data[0]["verdict"] == "ERROR"
        assert "No files were inspected" in data[0]["input_error"]
        assert data[0]["inspected"] == {}
        assert data[0]["not_inspected"] == []
        assert data[0]["skipped"] is None
        assert data[0]["structural_findings"] == []
        assert data[0]["herm"] is None

    def test_empty_scan_sarif_is_unsuccessful_and_nonzero(self, tmp_path, capsys):
        (tmp_path / "README.md").write_text("# hi\n", encoding="utf-8")

        exit_code = main(["scan", str(tmp_path), "--format", "sarif"])

        assert exit_code == 1
        document = json.loads(capsys.readouterr().out)
        invocation = document["runs"][0]["invocations"][0]
        assert invocation["executionSuccessful"] is False
        assert "No files were inspected" in invocation["toolExecutionNotifications"][0]["message"]["text"]

    def test_allow_empty_restores_exit_zero(self, tmp_path, capsys):
        (tmp_path / "README.md").write_text("# hi\n", encoding="utf-8")

        exit_code = main(["scan", str(tmp_path), "--allow-empty", "--format", "json"])

        assert exit_code == 0
        captured = capsys.readouterr()
        assert json.loads(captured.out) == []
        assert "No matching files found to scan." in captured.err
        assert "Error:" not in captured.err

    def test_allow_empty_sarif_agrees_with_the_exit_status(self, tmp_path, capsys):
        """The whole point of the zero-file contract is that the report and the
        process status never disagree. `--allow-empty` is an accepted outcome,
        so SARIF must not declare the run unsuccessful at exit 0."""
        (tmp_path / "README.md").write_text("# hi\n", encoding="utf-8")

        exit_code = main(["scan", str(tmp_path), "--allow-empty", "--format", "sarif"])

        assert exit_code == 0
        document = json.loads(capsys.readouterr().out)
        invocation = document["runs"][0]["invocations"][0]
        assert invocation["executionSuccessful"] is True
        assert "toolExecutionNotifications" not in invocation

    def test_write_baseline_empty_scan_error_is_unchanged(self, tmp_path, capsys):
        (tmp_path / "README.md").write_text("# hi\n", encoding="utf-8")
        baseline = tmp_path / "baseline.json"

        exit_code = main(["scan", str(tmp_path), "--format", "json", "--write-baseline", str(baseline)])

        assert exit_code == 1
        captured = capsys.readouterr()
        assert json.loads(captured.out) == []
        assert "No files were successfully scanned" in captured.err
        assert f"baseline {baseline} was not written." in captured.err
        assert not baseline.exists()

    def test_scan_utf16_file_with_bom_exits_1_with_actionable_error(self, tmp_path, capsys):
        utf16_file = tmp_path / "agent.yaml"
        utf16_file.write_bytes(b"\xff\xfe" + "system_prompt: You are helpful.\n".encode("utf-16-le"))

        exit_code = main(["scan", str(utf16_file), "--format", "json"])

        assert exit_code == 1
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        assert len(data) == 1
        assert data[0]["verdict"] == "ERROR"
        err = data[0]["input_error"]
        assert "LintLang reads UTF-8" in err
        assert "appears to be UTF-16 encoded" in err
        assert "save or convert the file as UTF-8" in err
        assert "appears to be UTF-16 encoded" in captured.err

    def test_scan_arbitrary_non_utf8_bytes_exits_1_with_actionable_error(self, tmp_path, capsys):
        bad_file = tmp_path / "bad.json"
        bad_file.write_bytes(b"\x80\x81\x82\xff")

        exit_code = main(["scan", str(bad_file), "--format", "json"])

        assert exit_code == 1
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        assert len(data) == 1
        assert data[0]["verdict"] == "ERROR"
        err = data[0]["input_error"]
        assert "File is not valid UTF-8" in err
        assert "LintLang requires UTF-8 encoding" in err
        assert "File is not valid UTF-8" in captured.err
