"""Merge precedence must agree across supported YAML loaders."""

import itertools

import pytest
import yaml

from lintlang.parsers import _BoundedSafeLoader, _TolerantLoader, parse_source
from lintlang.scanner import scan_source


@pytest.mark.parametrize("loader", [_BoundedSafeLoader, _TolerantLoader])
def test_merge_order_and_override(loader):
    # In a merge list, the first mapping wins. A local key always
    # overrides the inherited one, regardless of its position.
    for names in itertools.product("abc", repeat=3):
        refs = ", ".join(f"*{name}" for name in names)
        source = (
            "a: &a {name: alpha, left: 1}\n"
            "b: &b {name: beta, right: 2}\n"
            "c: &c {<<: [*a, *b], name: gamma, extra: 3}\n"
            f"result: {{<<: [{refs}]}}\n"
            f"local: {{name: local, <<: [{refs}]}}\n"
        )
        data = yaml.load(source, Loader=loader)
        expected = {}
        for name in reversed(names):
            expected.update(data[name])
        assert list(data["result"].items()) == list(expected.items())
        assert list(data["local"].items()) == list(dict(expected, name="local").items())


def test_skill_metadata_merge():
    config = parse_source(
        "---\nname: sample\n"
        "a: &a {description: Read contact records.}\n"
        "b: &b {description: Write contact records.}\n"
        "<<: [*a, *b]\n---\nOnly read records.",
        "sample/SKILL.md",
    )
    assert config.skill.description == "Read contact records."


@pytest.mark.parametrize(
    ("front_matter", "line", "column"),
    [
        ('name: sample\ndescription: First\n"description": Second', 4, 1),
        ("name: sample\nmetadata:\n  - owner: first\n    owner: second", 5, 5),
        ("metadata:\n  &owner owner: first\n  *owner: second", 4, 3),
        ("a: &a {owner: first}\nb: &b {owner: second}\n<<: *a\n<<: *b", 5, 1),
    ],
)
def test_skill_front_matter_rejects_duplicate_authored_keys(front_matter, line, column):
    with pytest.raises(ValueError, match=rf"Duplicate YAML key in SKILL\.md front matter at line {line}, column {column}$"):
        parse_source(f"---\n{front_matter}\n---\nReturn JSON.\n", "sample/SKILL.md")


def test_skill_front_matter_preserves_merge_overrides_and_reused_aliases():
    config = parse_source(
        "---\nname: sample\n"
        "a: &a {description: First}\n"
        "b: &b {description: Second}\n"
        "combined: &combined {<<: [*a, *b, *a], description: Local}\n"
        "<<: [*combined, *a, *combined]\n"
        "description: Selected\n"
        '"<<": Literal\n'
        "---\nReturn JSON.\n",
        "sample/SKILL.md",
    )
    assert config.skill.description == "Selected"
    assert config.system_prompt == "Return JSON."


def test_duplicate_key_check_stays_in_skill_front_matter():
    assert parse_source("system_prompt: First\nsystem_prompt: Second", "agent.yaml").system_prompt == "Second"
    document = "---\nname: sample\ndescription: First\ndescription: Second\n---\nReturn JSON.\n"
    assert parse_source(document, "docs/README.md").system_prompt == "Return JSON."
    assert parse_source(document, ".claude/agents/sample.md").skill.description == "Second"
    body = "description: First\ndescription: Second"
    assert parse_source(body, "sample/SKILL.md").system_prompt == body


@pytest.mark.parametrize("invalid", ["1", "[1]", "[{valid: 1}, []]"])
def test_merge_member_requires_mapping(invalid):
    with pytest.raises(yaml.constructor.ConstructorError):
        parse_source(f"merged: {{<<: {invalid}}}", "example.yaml")


def test_merge_alias_pair_storage_is_bounded():
    loader = _TolerantLoader(
        "base: &base {name: alpha, description: sample}\n"
        "combined: &both {<<: [*base, *base, *base]}\n"
        "target: {<<: [*both, *base, *both]}\n"
    )
    try:
        node = loader.get_single_node().value[-1][1]
        loader.flatten_mapping(node)
        assert len(node.value) <= 4
        assert loader.construct_mapping(node) == {"name": "alpha", "description": "sample"}
    finally:
        loader.dispose()


def test_repeated_merge_aliases_keep_findings_but_exhaust_location_budget():
    # Construction collapses reused pairs. Marks still depend on walking the
    # authored merge graph, which doubles its traversal cost at each level.
    source = "base: &a0 {name: query, description: Handle data.}\n"
    for n in range(1, 17):
        source += f"m{n}: &a{n} {{<<: [*a{n-1}, *a{n-1}]}}\n"
    result = scan_source(source + "tools: [*a16]\n", "merged.yaml")
    assert result.structural_findings
    assert all(f.source_region is None for f in result.structural_findings)
