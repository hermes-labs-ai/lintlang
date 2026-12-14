"""Model-facing description aliases must not switch off registry traversal."""

import json
from pathlib import Path

import pytest

from lintlang.ingestion import discover_tools
from lintlang.scanner import scan_file, scan_source


def scan(tools):
    return scan_source(json.dumps({"system_prompt": "Return JSON.", "tools": tools}), "agent.json", explicit=True)


@pytest.mark.parametrize("key", ["modelDescription", "model_description", "description_for_model"])
@pytest.mark.parametrize("sibling", [False, True])
def test_description_only_leaf_matches_conventional_spelling(key, sibling):
    other = {"search": {"description": "Look up product availability by postal code."}} if sibling else {}
    reference = scan({**other, "lookup": {"description": "Handle"}})
    result = scan({**other, "lookup": {key: "Handle"}})
    assert result.inspected == reference.inspected
    assert not result.notes
    assert any(f.code == "H1.2" and "lookup" in f.description for f in result.structural_findings)
    assert [f.code for f in result.structural_findings] == [f.code for f in reference.structural_findings]


@pytest.mark.parametrize("sibling_first", [True, False])
def test_leaf_keeps_generic_traversal_for_sibling_registries(sibling_first):
    leaf = {"lookup": {"modelDescription": "Handle"}}
    strong = {"name": "output", "description": "Handle", "inputSchema": {"type": "object"}}
    sibling = {"vendor": {"registry": [strong]}}
    result = discover_tools({"tools": (sibling | leaf if sibling_first else leaf | sibling)})
    assert [t.path for t in result.tools] == ["tools.vendor.registry[0]"]
    assert result.dropped == ["tools.lookup"]


def test_ambiguous_group_keeps_coverage_note():
    result = scan({
        "search": {"description": "Search for matching source files in the repository."},
        "shared": {"tools": None, "modelDescription": "Do not infer the nested group."},
    })
    assert result.inspected["tools"] == 1 and "tools.shared" in result.notes[0]


def test_leaf_fixture_uses_actual_location():
    result = scan_file(Path(__file__).resolve().parents[1] / "samples/discovery/keyed-description.json")
    finding = next(f for f in result.structural_findings if f.code == "H1.2")
    assert finding.source_region and finding.source_region.start_line == 3


def test_alias_only_sibling_cannot_hide_described_metadata():
    result = scan({
        "lookup": {"modelDescription": "Look up product availability by postal code."},
        "delete": {"modelDescription": "Handle", "strict": True},
    })
    assert result.notes
    assert not result.inspected.get("tools")


def test_unclaimed_sibling_cannot_be_silenced_by_a_leaf():
    result = scan({
        "search": {"modelDescription": "Handle"},
        "ambiguous": [{"name": "lookup", "description": "Handle"}],
    })
    assert any("tools.ambiguous[0]" in note for note in result.notes)
