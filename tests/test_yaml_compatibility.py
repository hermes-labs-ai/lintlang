"""Merge precedence must agree across supported YAML loaders."""

import itertools

import pytest
import yaml

from lintlang.parsers import _BoundedSafeLoader, _TolerantLoader, parse_source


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
