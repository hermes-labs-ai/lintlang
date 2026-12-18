"""Keep independent Python literal occurrences separate through scoring."""
import io
import tokenize
from pathlib import Path

import pytest

from lintlang.extractors import extract_from_python
from lintlang.scanner import scan_python_file, scan_python_source

SAMPLE = Path(__file__).parents[1] / "samples/fixtures/python-extraction/pipeline.py"


def test_tool_lines_belong_to_the_literal_even_with_repeated_or_dotted_names():
    result = scan_python_file(SAMPLE)
    assert result.input_error is None
    assert sorted(
        (f.code, f.source_region.start_line)
        for f in result.structural_findings if f.pattern_id in {"H1", "H3"}
    ) == [("H1.1", 8), ("H1.1", 9), ("H1.4", 9), ("H3", 8)]


@pytest.mark.parametrize("name", ["a.b", "a vs tool:b", "a.parameters", "a"])
def test_nested_property_retains_owning_tool_line(name):
    source = (
        "first = Tool(name='a', parameters={})\n"
        f"other = Tool(name={name!r}, "
        "parameters={'properties': {'person': {'type': 'object', 'properties': {'email': {}}}}})\n"
        "last = Tool(name='a', parameters={})"
    )
    result = scan_python_source(source, "pipeline.py", patterns=["H3"])
    assert [f.location for f in result.structural_findings] == [
        f"tool:{name}.parameters.person", f"tool:{name}.parameters.person.email",
    ]
    assert all(f.source_region and f.source_region.start_line == 2 for f in result.structural_findings)


@pytest.mark.parametrize("wrapper", ["[{}]", "({},{})", "{{{}}}", "{}"])
def test_collections_starting_on_same_line_do_not_share_names(wrapper):
    tool = "Tool(name='lookup', parameters={})"
    statement = wrapper.format(tool, "None")
    separate = scan_python_source(f"a = {statement}; b = {statement}", "pipeline.py")
    assert separate.inspected["tools"] == 2
    assert all(f.code != "H1.4" for f in separate.structural_findings)
    together = scan_python_source(f"tools = [{tool}, {tool}]", "pipeline.py")
    assert sum(f.code == "H1.4" for f in together.structural_findings) == 1


@pytest.mark.parametrize("reverse", [False, True])
def test_prompts_with_identical_prefix_keep_distinct_instruction_tails(reverse):
    lines = SAMPLE.read_text(encoding="utf-8").splitlines()[2:4]
    if reverse:
        lines.reverse()
    source = "\n".join([*lines, *lines])
    result = scan_python_source(source, "pipeline.py")
    expected = 1 if reverse else 2
    assert [f.source_region.start_line for f in result.structural_findings if f.code == "H2"] == [expected]
    assert result.inspected == {"python_prompts": 2}


def test_numeric_annotations_do_not_make_boolean_flags_thresholds():
    source = SAMPLE.read_text(encoding="utf-8") + (
        "agent.cutoff: float = 0.6\n"
        "min_score: float\n"
        "confidence_count: int = 5\n"
        "min_score: int = 0\n"
        "enabled_threshold: bool = True\n"
    )
    thresholds = extract_from_python(source).thresholds
    assert all(not t.has_comment for t in thresholds)
    assert [(t.name, t.value, t.line) for t in thresholds] == [
        ("CONFIDENCE_THRESHOLD", 0.75, 12), ("cutoff", 0.6, 15),
    ]


@pytest.mark.parametrize("source", [
    "tools, extra = [Tool(name='lookup', parameters={})], Tool(name='lookup', parameters={})",
    "registry.add(name='lookup', parameters={}).add(name='lookup', parameters={})",
])
def test_distinct_owners_can_start_at_the_same_ast_position(source):
    result = scan_python_source(source, "tools.py")
    assert result.inspected["tools"] == 2
    assert not any(f.code == "H1.4" for f in result.structural_findings)


def test_long_f_string_excludes_the_literal_fragments_as_separate_prompts():
    prefix = "You are an assistant. " + "Read the order details before responding. " * 6
    source = f'SYSTEM_PROMPT = f"{prefix}Keep trying until it works. {{order}}"'
    extracted = extract_from_python(source)
    assert [p.text for p in extracted.prompts] == [prefix + "Keep trying until it works. {...}"]


@pytest.mark.parametrize("line", [
    'notes = "# calibrated on 100 examples"',
    "trace = '''# measured\n# tested and validated'''",
    'url = f"https://example.org/#{value} tested"',
    '"""Example\n# calibrated on a dev set\n"""',
    "# uncalibrated",
    "# not calibrated",
    "# untested assumption",
    "# calibration pending",
    "# not yet validated",
    "# not empirically validated",
    "# never empirically tested",
    "# not calibrated or validated",
    "# not calibrated and tested",
    "# not calibrated/validated",
    "# never calibrated, tested, or validated",
    "# no calibration experiment",
    "# calibration experiment pending",
    "# calibration: pending",
    "# hasn't been validated",
    "# not properly tested",
    "# un-tested",
    "# unrecalibrated",
    pytest.param("# not " + "validated or " * 4096 + "tested", id="long-denied-run"),
])
def test_calibration_requires_a_real_comment_with_evidence_language(line):
    result = scan_python_source(f"{line}\ncutoff = 0.5", "model.py")
    assert [f.code for f in result.structural_findings] == ["P1"]


@pytest.mark.parametrize("newline", ["\n", "\r", "\r\n"])
def test_only_comment_tokens_count_with_physical_line_numbers(newline):
    source = newline.join([
        'fragment = "a\u2028b\u2028c\u2028d"',
        'note = "# TODO measured"  # Calibrated on a dev set',
        'cutoff = 0.5',
    ])
    [t] = extract_from_python(source).thresholds
    assert t.line == 3 and t.has_comment
    assert t.comment_text == "Calibrated on a dev set"


def test_uncertain_calibration_comment_after_string_is_still_reported():
    source = 'tag = "# calibration"  # TODO check empirical distribution\nmin_score = 1'
    [finding] = scan_python_source(source, "model.py").structural_findings
    assert finding.code == "P1" and finding.severity.value == "low"
    assert "# calibration" not in finding.evidence


@pytest.mark.parametrize("evidence", [
    "Recalibrated on the 2026 development set",
    "precalibrated on held-out data",
    "backtested on two years of data",
    "finetuned on the dev set",
    "hand_tuned on the dev set",
    "from distributions of prior scores",
    "not calibrated on prod; validated on dev",
    "calibration experiment pending; measured on the dev set",
])
def test_positive_calibration_survives_word_and_clause_boundaries(evidence):
    result = scan_python_source(f"# {evidence}\ncutoff = 0.5", "model.py")
    assert result.input_error is None
    assert result.inspected == {"python_thresholds": 1}
    assert not result.structural_findings


def test_valid_line_continuation_may_confuse_older_tokenizers():
    source = (
        "class A:\n    def f(self):\n        x = 1\n"
        "\\\n        y = 2\n        w = 3\n    cutoff = 0.5\n"
    )
    result = scan_python_source(source, "model.py")
    assert result.inspected == {"python_thresholds": 1}
    try:
        list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, SyntaxError):
        assert "calibration comments" in result.input_error
        assert not result.structural_findings
    else:
        assert result.input_error is None
        assert [f.code for f in result.structural_findings] == ["P1"]


@pytest.mark.parametrize("error", [tokenize.TokenError, IndentationError, SyntaxError])
def test_incomplete_token_stream_keeps_ast_results_and_reports_failure(monkeypatch, error):
    source = (
        "# calibrated on dev\ncutoff = 0.6\nmin_score = 1\n"
        'PROMPT = "You are a translator. Respond in JSON with a concise summary. Keep trying until it works."\n'
        'tool = Tool(name="lookup", description="Retrieve a specific record.", parameters={})\n'
    )
    calls = 0
    generate = tokenize.generate_tokens

    def incomplete(readline):
        nonlocal calls
        calls += 1
        yield next(generate(readline))
        raise error("private comment content")

    with monkeypatch.context() as patch:
        patch.setattr(tokenize, "generate_tokens", incomplete)
        result = scan_python_source(source, "model.py")
    assert calls == 1
    assert "calibration comments" in result.input_error
    assert "private comment content" not in result.input_error
    assert result.inspected["python_thresholds"] == 2
    assert result.inspected["python_prompts"] == 1
    assert result.inspected["tools"] == 1
    assert [f.code for f in result.structural_findings] == ["H2"]


def test_python_extraction_keeps_breadth_first_order_and_first_prompt_location():
    source = '''"""You are the narrator. Analyze the user message and return JSON for the introduction."""
async def nested():
    """You are the author. Analyze the user message and return JSON for the nested function."""
    prompt = "You are a reviewer. Analyze the user message and return a structured JSON response."
    threshold = 0.45
    first = Tool(name="nested", parameters={})

prompt = "You are a reviewer. Analyze the user message and return a structured JSON response."
threshold = 0.65
second = Tool(name="top", parameters={})
f"You are the editor. Analyze the user message and return JSON for {section}."
'''
    result = extract_from_python(source)
    # The shallower duplicate is visited first, despite its later source line.
    assert [p.line_start for p in result.prompts] == [8]
    assert [(t.line, t.value) for t in result.thresholds] == [(9, 0.65), (5, 0.45)]
    assert [(t.name, t.line, t.group) for t in result.tools] == [
        ("top", 10, "literal@0"), ("nested", 6, "literal@1"),
    ]
