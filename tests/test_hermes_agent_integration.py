from __future__ import annotations

import json
from importlib.metadata import EntryPoint
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import yaml

from lintlang.integrations.hermes_agent import _is_instruction_surface, pre_verify, register


class FakePluginContext:
    def __init__(self) -> None:
        self.hooks: list[tuple[str, object]] = []

    def register_hook(self, name: str, callback: object) -> None:
        self.hooks.append((name, callback))


def test_registers_documented_pre_verify_hook() -> None:
    ctx = FakePluginContext()
    register(ctx)
    assert ctx.hooks == [("pre_verify", pre_verify)]


def test_entry_point_loads_register_function() -> None:
    entry_point = EntryPoint(
        name="lintlang",
        value="lintlang.integrations.hermes_agent:register",
        group="hermes_agent.plugins",
    )
    assert entry_point.load() is register


def test_managed_plugin_declares_and_reuses_the_released_hook() -> None:
    plugin = Path(__file__).resolve().parents[1] / "integrations" / "hermes-agent"
    manifest = yaml.safe_load((plugin / "plugin.yaml").read_text(encoding="utf-8"))
    assert manifest["name"] == "lintlang"
    assert manifest["provides_hooks"] == ["pre_verify"]
    assert manifest["python_dependencies"] == [f"lintlang=={manifest['version']}"]

    spec = spec_from_file_location("managed_lintlang_plugin", plugin / "__init__.py")
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.register is register


def test_managed_plugin_output_example_and_replay_commands(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    plugin = root / "integrations" / "hermes-agent"
    manifest = yaml.safe_load((plugin / "plugin.yaml").read_text(encoding="utf-8"))
    guide = (plugin / "README.md").read_text(encoding="utf-8")
    integrations = (root / "docs" / "integrations.md").read_text(encoding="utf-8")
    section = integrations.split("## Hermes Agent\n", 1)[1].split("\n## ", 1)[0]
    command = f"uvx --from {manifest['python_dependencies'][0]} lintlang scan "
    assert command + "tools-list.json --fail-on fail" in guide
    assert command + "path/to/AGENTS.md --fail-on fail" in guide
    assert command + "<path> --fail-on fail" in section

    example = json.loads(guide.split("```json\n", 1)[1].split("\n```", 1)[0])
    path = tmp_path / "tools-list.json"
    path.write_text(json.dumps(example), encoding="utf-8")
    response = pre_verify(coding=True, attempt=0, changed_paths=[str(path)])
    assert response is not None and response["action"] == "continue"
    assert "H2" in response["message"]
    assert pre_verify(coding=True, attempt=1, changed_paths=[str(path)]) is None

    example["result"]["tools"][0]["outputSchema"]["description"] = "Retry once, then stop."
    path.write_text(json.dumps(example), encoding="utf-8")
    assert pre_verify(coding=True, attempt=0, changed_paths=[str(path)]) is None


def test_instruction_surface_scope_is_narrow() -> None:
    assert _is_instruction_surface(Path("AGENTS.md"))
    assert _is_instruction_surface(Path("plugins/weather/tools.py"))
    assert not _is_instruction_surface(Path("src/database.py"))
    assert not _is_instruction_surface(Path("README.md"))


def test_fail_keeps_one_coding_turn_open(tmp_path) -> None:
    prompt = tmp_path / "prompts" / "agent.yaml"
    prompt.parent.mkdir()
    prompt.write_text('tools:\n  - name: lookup\n    description: "Do stuff"\n', encoding="utf-8")

    result = pre_verify(coding=True, attempt=0, changed_paths=[str(prompt)])

    assert result is not None
    assert result["action"] == "continue"
    assert "lintlang scan" in result["message"]
    assert str(prompt) in result["message"]


def test_pass_review_non_coding_and_retry_do_not_nudge(tmp_path) -> None:
    prompt = tmp_path / "AGENTS.md"
    prompt.write_text(
        "You are a bounded assistant. Use the lookup tool only for current records. "
        "Stop after one attempt and report any missing record.",
        encoding="utf-8",
    )

    assert pre_verify(coding=True, attempt=0, changed_paths=[str(prompt)]) is None
    assert pre_verify(coding=False, attempt=0, changed_paths=[str(prompt)]) is None
    assert pre_verify(coding=True, attempt=1, changed_paths=[str(prompt)]) is None
