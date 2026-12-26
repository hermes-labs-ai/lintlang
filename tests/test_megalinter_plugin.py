from __future__ import annotations

import json
from pathlib import Path

import yaml

from lintlang.cli import main

ROOT = Path(__file__).resolve().parents[1]
DESCRIPTOR = (
    ROOT
    / "mega-linter-plugin-lintlang"
    / "lintlang.megalinter-descriptor.yml"
)


def _descriptor() -> dict:
    return yaml.safe_load(DESCRIPTOR.read_text(encoding="utf-8"))


def test_default_docker_example_preserves_megalinter_checks() -> None:
    readme = DESCRIPTOR.with_name("README.md").read_text(encoding="utf-8")
    configure = readme.split("## Configure\n", 1)[1].split("\n## ", 1)[0]
    remote, local = configure.split("```yaml\n")[1:3]

    # Starting an ENABLE or ENABLE_LINTERS list changes activation for other linters.
    for block in (remote, local):
        example = yaml.safe_load(block.split("```", 1)[0])
        assert set(example) == {"PLUGINS"}
        [url] = example["PLUGINS"]
        assert url.endswith(f"/{DESCRIPTOR.relative_to(ROOT).as_posix()}")


def test_megalinter_descriptor_contract(stable_version) -> None:
    descriptor = _descriptor()

    assert descriptor["descriptor_id"] == "AI"
    assert descriptor["descriptor_type"] == "other"
    assert descriptor["descriptor_flavors"] == ["all_flavors"]
    assert "file_extensions" not in descriptor
    assert descriptor["file_names_regex"] == [
        r"(?i:(AGENTS|CLAUDE|GEMINI)\.md)",
        r"(?i:.*(agent|agents|prompt|prompts|tool|tools|skill|skills|system|instruction|instructions).*\.(json|md|prompt|py|txt|yaml|yml))",
    ]

    assert len(descriptor["linters"]) == 1
    linter = descriptor["linters"][0]
    assert linter["linter_name"] == "lintlang"
    assert linter["name"] == "AI_LINTLANG"
    assert "(https://lintlang.ai/integrations/megalinter#native-mode-beta)" in linter["linter_text"]
    assert linter["cli_lint_mode"] == "list_of_files"
    assert linter["supported_cli_lint_modes"] == ["list_of_files"]
    assert linter["cli_lint_extra_args"] == ["scan", "--fail-on", "fail"]
    assert linter["can_output_sarif"] is True
    assert linter["cli_sarif_args"] == ["--format", "sarif"]
    assert linter["install"]["dockerfile"] == [
        f"RUN pip install --no-cache-dir lintlang=={stable_version}"
    ]

def test_native_descriptor_adds_only_native_host_configuration(stable_version) -> None:
    native_path = DESCRIPTOR.parent / "native" / DESCRIPTOR.name
    native = yaml.safe_load(native_path.read_text(encoding="utf-8"))

    assert native["linters"][0].pop("native_install") == {
        "method": "runtime_provided",
        "version": stable_version,
        "suggest": dict.fromkeys(
            ("darwin", "linux", "windows"),
            f"python -m pip install lintlang=={stable_version}",
        ),
        "platforms": ["linux/amd64", "linux/arm64", "darwin/amd64", "darwin/arm64", "windows/amd64"],
    }
    assert native == _descriptor()


def test_megalinter_invocation_passes_clean_and_fails_bad_fixture() -> None:
    linter = _descriptor()["linters"][0]
    prefix = linter["cli_lint_extra_args"]

    assert main([*prefix, str(ROOT / "samples" / "clean_config.yaml")]) == 0
    assert main([*prefix, str(ROOT / "samples" / "bad_tool_descriptions.yaml")]) == 1


def test_megalinter_sarif_preserves_exit_and_result_locations(capsys) -> None:
    linter = _descriptor()["linters"][0]
    args = [*linter["cli_lint_extra_args"], *linter["cli_sarif_args"]]
    for fixture, exit_code in (("clean_config.yaml", 0), ("bad_tool_descriptions.yaml", 1)):
        assert main([*args, str(ROOT / "samples" / fixture)]) == exit_code
        report = json.loads(capsys.readouterr().out)
        assert report["version"] == "2.1.0"
        results = report["runs"][0]["results"]
        assert bool(results) == bool(exit_code)
        for item in results:
            location = item["locations"][0]["physicalLocation"]
            assert location["artifactLocation"]["uri"].endswith(fixture)
            assert location["region"]["startLine"] >= 1


def test_megalinter_list_of_files_batch_fails_only_on_known_finding(
    tmp_path: Path,
) -> None:
    """Mirror the real ``oxsecurity/megalinter-python:v9.4.0`` list_of_files call.

    MegaLinter passes every kept file in one command:
    ``lintlang scan --fail-on fail <file> <file> ...``. The batch must exit 1
    when exactly one file carries a known FAIL verdict, and exit 0 once that
    file is removed, without unrelated ``.md``/``.py``/``.txt``/``.json``
    files producing findings.
    """
    linter = _descriptor()["linters"][0]
    prefix = linter["cli_lint_extra_args"]

    bad = tmp_path / "bad_tool_descriptions.yaml"
    bad.write_text(
        (ROOT / "samples" / "bad_tool_descriptions.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    clean = tmp_path / "clean_config.yaml"
    clean.write_text(
        (ROOT / "samples" / "clean_config.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    unrelated = [
        tmp_path / "README.md",
        tmp_path / "notes.txt",
        tmp_path / "package.json",
        tmp_path / "app.py",
    ]
    unrelated[0].write_text("# Fixture\n\nOrdinary readme text.\n", encoding="utf-8")
    unrelated[1].write_text("plain notes, nothing prompt-like\n", encoding="utf-8")
    unrelated[2].write_text('{"name": "demo", "version": 1}\n', encoding="utf-8")
    unrelated[3].write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")

    batch = [str(clean), *(str(path) for path in unrelated)]

    assert main([*prefix, str(bad), *batch]) == 1
    assert main([*prefix, *batch]) == 0


def test_megalinter_report_example_reproduces_retry_finding_and_repair(tmp_path, capsys, monkeypatch) -> None:
    linter = _descriptor()["linters"][0]
    readme = DESCRIPTOR.with_name("README.md").read_text(encoding="utf-8")
    section = readme.split("## Reproduce a retry finding", 1)[1].split("\n## ", 1)[0]
    fixture = "examples/real-world/retry-bounds/fixtures/unbounded/retry-example/SKILL.md"
    url = (
        "https://lintlang.ai/playground?mode=skill#github=hermes-labs-ai/lintlang/blob/"
        f"6f72b73f07ec617feb04a0e119da6309dec19951/{fixture}"
    )
    assert url in section and url in linter["linter_text"]
    assert "leave ENABLE_LINTERS unset" in linter["linter_text"]

    monkeypatch.chdir(tmp_path)
    skill = Path("retry-example/SKILL.md")
    skill.parent.mkdir()
    lines = (ROOT / fixture).read_text(encoding="utf-8").splitlines()
    assert lines[11] == "Retry until success."
    repair, = [line.removeprefix("> ") for line in section.splitlines() if line.startswith("> ")]
    args = [*linter["cli_lint_extra_args"], *linter["cli_sarif_args"], str(skill)]
    for instruction, exit_code in [(lines[11], 1), (repair, 0)]:
        lines[11] = instruction
        skill.write_text("\n".join(lines) + "\n", encoding="utf-8")
        assert main(args) == exit_code
        results = json.loads(capsys.readouterr().out)["runs"][0]["results"]
        if exit_code:
            finding, = results
            assert finding["ruleId"] == "H2"
            assert finding["locations"][0]["physicalLocation"]["region"]["startLine"] == 12
        else:
            assert results == []
