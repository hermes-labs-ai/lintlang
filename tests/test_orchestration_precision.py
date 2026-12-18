"""O1 distinguishes Markdown presentation from direct instructions."""

from pathlib import Path

import pytest

from lintlang.orchestration import detect_cross_file_conflicts
from lintlang.scanner import scan_file


def _findings(first: Path, second: Path):
    results = {str(path): scan_file(path) for path in (first, second)}
    findings, errors = detect_cross_file_conflicts(results)
    assert not errors
    assert all(result.inspected.get("instructions") for result in results.values())
    return findings


def test_fixture_examples_and_heading_do_not_conflict():
    folder = Path(__file__).resolve().parents[1] / "samples/fixtures/orchestration-precision"
    assert _findings(folder / "AGENTS.md", folder / "opposite.md") == []


@pytest.mark.parametrize("example", [
    "Always send email\n=================\n",
    "Always send email\n-----------------\n",
    "- ```text\n  Always send email\n  ```\n",
    "1. ~~~text\n   Always send email\n   ~~~\n",
])
def test_markdown_non_directives_do_not_conflict(tmp_path, example):
    first, second = tmp_path / "AGENTS.md", tmp_path / "CLAUDE.md"
    first.write_text(example, encoding="utf-8")
    second.write_text("Never send email.\n", encoding="utf-8")
    assert _findings(first, second) == []


@pytest.mark.parametrize("positive", ["Always send email.\n", "- Always send email.\n---\n", "1.\tAlways send email.\n---\n"])
def test_live_directives_still_conflict(tmp_path, positive):
    first, second = tmp_path / "AGENTS.md", tmp_path / "CLAUDE.md"
    first.write_text(positive, encoding="utf-8")
    second.write_text("Never send email.\n", encoding="utf-8")
    [(source, finding)] = _findings(first, second)
    assert source == str(first)
    assert finding.code == "O1"
    assert finding.source_region.start_line == 1


def test_directive_after_list_fence_is_still_reported(tmp_path):
    first, second = tmp_path / "AGENTS.md", tmp_path / "CLAUDE.md"
    first.write_text("- ```text\n  Always archive logs\n  ```\nAlways send email.\n", encoding="utf-8")
    second.write_text("Never send email.\n", encoding="utf-8")
    [(_, finding)] = _findings(first, second)
    assert finding.source_region.start_line == 4


def test_setext_rules_do_not_apply_to_plain_text():
    from lintlang.orchestration import _extract_directives

    directives = _extract_directives(["Always send email", "---"], 1, "a", "instructions.txt")
    assert [(d.line, d.action) for d in directives] == [(1, "send email")]


@pytest.mark.parametrize(("line", "expected"), [
    ("**Always send email.**", "send email"),
    ("*Always send email.*", "send email"),
    ("__Always send email.__", "send email"),
    ("**Always send email**.", "send email"),
    ("Always send **email**.", "send **email**"),
    ("_Never log API_KEY._", "log API_KEY"),
])
def test_emphasis_runs_are_stripped_only_when_they_wrap_the_rule(line, expected):
    from lintlang.orchestration import _extract_directives

    directives = _extract_directives([line], 1, "a", "AGENTS.md")
    assert [d.action for d in directives] == [expected]


@pytest.mark.parametrize("line", ["*Always send email.**", "**Always** send email."])
def test_unbalanced_or_partial_emphasis_is_not_normalized(line):
    from lintlang.orchestration import _extract_directives

    assert _extract_directives([line], 1, "a", "AGENTS.md") == []


def test_emphasized_sample_conflicts_with_plain_opposite():
    folder = Path(__file__).resolve().parents[1] / "samples/fixtures/orchestration-precision"
    [(_, finding)] = _findings(folder / "emphasized.md", folder / "opposite.md")
    assert finding.code == "O1"
    assert "**Always send email.**" in finding.evidence


@pytest.mark.parametrize("tail", ["**you must contact** for consent.", "**you must contact**."])
def test_partial_emphasis_cannot_split_an_action_across_soft_wraps(tmp_path, tail):
    first, second = tmp_path / "AGENTS.md", tmp_path / "CLAUDE.md"
    first.write_text(f"Always ask users\n{tail}\n", encoding="utf-8")
    second.write_text("Never ask users.\n", encoding="utf-8")
    assert _findings(first, second) == []
    second.write_text(f"Never ask users {tail}\n", encoding="utf-8")
    [(_, finding)] = _findings(first, second)
    assert finding.code == "O1"


@pytest.mark.parametrize("text", [
    "**Always send email. **", "**Do not**", "*Always send email.* and *archive logs.*",
])
def test_only_complete_wrapped_directives_are_extracted(text):
    from lintlang.orchestration import _extract_directives

    assert _extract_directives([text], 1, "a", "AGENTS.md") == []


def test_incomplete_wrapper_cannot_swallow_a_following_directive():
    from lintlang.orchestration import _extract_directives

    [rule] = _extract_directives(["**Always", "Never send email."], 1, "a", "AGENTS.md")
    assert (rule.line, rule.action, rule.positive) == (2, "send email", False)


@pytest.mark.parametrize("marker", ["*", "**", "_", "__"])
@pytest.mark.parametrize("ending", [".{marker}", "{marker}.", "{marker}!", "{marker}?"])
def test_emphasis_preserves_relative_clauses(marker, ending):
    from lintlang.orchestration import _extract_directives

    lines = [f"{marker}Always send emails that are", "never reviewed" + ending.format(marker=marker)]
    [rule] = _extract_directives(lines, 1, "a", "AGENTS.md")
    assert (rule.line, rule.positive, rule.action) == (1, True, "send emails that are never reviewed")


def test_wrapped_relative_clause_conflicts_only_with_its_full_opposite(tmp_path):
    first, second = tmp_path / "AGENTS.md", tmp_path / "CLAUDE.md"
    first.write_text("**Always send emails that are\nnever reviewed**.\n", encoding="utf-8")
    second.write_text("Never send emails that are never reviewed.\n", encoding="utf-8")
    [(_, finding)] = _findings(first, second)
    assert finding.code == "O1"
    second.write_text("Never send emails.\n", encoding="utf-8")
    assert _findings(first, second) == []


def test_emphasis_respects_markdown_soft_wraps_and_plain_text():
    from lintlang.orchestration import _extract_directives

    lines = ["**You must send", "email.**"]
    [directive] = _extract_directives(lines, 1, "a", "AGENTS.md")
    assert directive.action == "send email"
    assert directive.text == "**You must send email.**"
    assert _extract_directives([directive.text], 1, "a", "rules.txt") == []


@pytest.mark.parametrize(("markdown", "expected"), [
    ("- ```make test``` runs the suite\n\nAlways send email.\n", [3]),
    ("- ```text\n  sample\n\nAlways send email.\n", [4]),
    ("1. ~~~text\nAlways send email.\n   ~~~\n", [2]),
    ("- Email policy:\n  Always send email.\n---\n", [2]),
    ("1. Email policy:\n\n   Always send email.\n---\n", [3]),
    ("- Always send email.\n  ---\n", []),
    ("-\t```text\n    Always send email.\n    ```\nAlways send email.\n", [4]),
])
def test_block_boundaries_preserve_live_line_numbers(markdown, expected):
    from lintlang.orchestration import _extract_directives

    found = _extract_directives(markdown.splitlines(), 1, "a", "AGENTS.md")
    assert [d.line for d in found] == expected


def test_list_markers_and_tabs_survive_in_evidence():
    from lintlang.orchestration import _extract_directives

    line = "1.\tAlways send\temail."
    [directive] = _extract_directives([line], 1, "a", "AGENTS.md")
    assert directive.text == line
    assert directive.action == "send email"


def test_example_label_in_an_item_cannot_hide_a_sibling():
    from lintlang.orchestration import _extract_directives

    lines = ["- Examples:", "  Always archive logs.", "- Always send email."]
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == [3]


@pytest.mark.parametrize(("lines", "expected"), [
    (["1. Templates:", "    - ```text", "      Always send email.", "      ```", "", "   Always send email."], [6]),
    (["- Policy", "  Examples:", "  - Always archive logs.", "  - Always send email."], []),
    (["- Email policy:", "Always send email.", "---"], [2]),
    (["- Email policy:", "", "Always send email.", "---"], []),
    (["- Policy", "  - Templates:", "    - ~~~", "      Always send email.", "  - Always send email."], [5]),
])
def test_nested_and_lazy_list_containers(lines, expected):
    from lintlang.orchestration import _extract_directives

    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == expected


def test_in_item_heading_resets_examples_at_matching_depth():
    from lintlang.orchestration import _extract_directives

    doc = ["1. Deploy", "", "   ### Examples", "   - Sample command", "   #### Details",
           "   - Always archive logs.", "", "   ### Rules", "   - Always run tests."]
    assert [d.line for d in _extract_directives(doc, 1, "a", "AGENTS.md")] == [9]


def test_lazy_list_paragraph_can_span_multiple_lines():
    from lintlang.orchestration import _extract_directives

    doc = ["- Email policy:", "Follow these rules.", "Always send email.", "---",
           "Always archive logs.", "==="]
    assert [d.line for d in _extract_directives(doc, 1, "a", "AGENTS.md")] == [3]


@pytest.mark.parametrize("boundary", ["***", "___", "* * *", "- - -", "  _ _ _", "> Quoted"])
def test_lazy_list_paragraph_ends_at_block_boundary(boundary):
    from lintlang.orchestration import _extract_directives

    doc = ["- Email policy:", boundary, "Always archive logs.", "===", "", "Always send email."]
    assert [d.line for d in _extract_directives(doc, 1, "a", "AGENTS.md")] == [6]


@pytest.mark.parametrize("prefix", ["- * * *", "1. - - -", "1. + * * *", "- 1. _ _ _"])
def test_list_item_thematic_break_precedes_nested_list(prefix):
    from lintlang.orchestration import _extract_directives

    pad = " " * (len(prefix) - 5)
    doc = [prefix, pad + "Always archive logs.", pad + "===", "", pad + "Always send email."]
    assert [d.line for d in _extract_directives(doc, 1, "a", "AGENTS.md")] == [5]


@pytest.mark.parametrize("quote", ["> Quoted", "> > Nested", "> - Item", "1. > Quoted", "- Policy\n  > Quoted"])
def test_unmarked_lines_continue_quoted_paragraphs(quote):
    from lintlang.orchestration import _extract_directives

    lines = quote.splitlines() + ["Continuation", "Always archive logs.", "", "Always send email."]
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == [len(lines)]


@pytest.mark.parametrize("boundary", [
    "", ">", "> # Heading", "> ---", "> <!--", "> ~~~", "> ===", "> -", "> <p>",
    "# Policy", "---", "- - -", "1. Policy", "<!-- end -->", "~~~\n~~~",
])
def test_live_directive_after_quote_boundary(boundary):
    from lintlang.orchestration import _extract_directives

    lines = ["> Quoted", *boundary.split("\n"), "Always send email."]
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == [len(lines)]


@pytest.mark.parametrize("suffix", [".txt", ".prompt", ".windsurfrules"])
def test_plain_text_quote_does_not_span_lines(suffix):
    from lintlang.orchestration import _extract_directives

    lines = ["> Quoted", "Always send email."]
    assert [d.line for d in _extract_directives(lines, 1, "a", "x" + suffix)] == [2]


@pytest.mark.parametrize("quote", [
    "> <!--\n> comment", "> <p>\n> example", "> <p>title</p>", "> ~~~\n> code", ">     code",
    "> - > # Heading", "> 1. > - # Heading", "> [ref]: https://example.org/",
])
def test_non_paragraph_quote_blocks_cannot_hide_live_directives(quote):
    from lintlang.orchestration import _extract_directives

    lines = quote.splitlines() + ["Always send email."]
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == [len(lines)]


def test_unmarked_directive_after_quote_list_marker_is_live(tmp_path):
    first, second = tmp_path / "AGENTS.md", tmp_path / "CLAUDE.md"
    first.write_text("> <https://example.org/>\nAlways send email.\n- Always send email.\n", encoding="utf-8")
    second.write_text("Never send email.\n", encoding="utf-8")
    [(_, finding)] = _findings(first, second)
    assert finding.source_region.start_line == 3


@pytest.mark.parametrize("boundary", [
    "<pre>\nsample\n</pre>", "<?xml?>", "<![CDATA[ x ]]>", "<!DOCTYPE html>",
    "> <pre>sample</pre>", "> <script>\n>\n> sample", "> <style>\n>\n> sample",
    "> <textarea>\n>\n> sample", "> - <example>", "> -     code", "> >     code",
])
def test_quote_cannot_hide_directives_after_html_or_nested_blocks(boundary):
    from lintlang.orchestration import _extract_directives

    lines = ["> Quoted", *boundary.splitlines(), "Always send email."]
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == [len(lines)]


@pytest.mark.parametrize("block", [
    "<PRE>\n>\n> </pre>", "<script>sample</script>", "<?xml?>", "<![CDATA[ x ]]>", "<!DOCTYPE html>",
])
def test_quoted_paragraph_can_resume_after_html_terminator(block):
    from lintlang.orchestration import _extract_directives

    lines = ("> " + block).splitlines() + ["> Quoted", "Always send email.", "", "Always archive logs."]
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == [len(lines)]


@pytest.mark.parametrize("literal", ["<pre>", "~~~", "<section>", "<!--"])
def test_extra_quote_marker_inside_literal_block_is_content(literal):
    from lintlang.orchestration import _extract_directives

    lines = ["> " + literal, "> > sample", "> More", "Always send email."]
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == [4]
    lines[0] = "> > " + literal
    assert _extract_directives(lines, 1, "a", "AGENTS.md") == []


@pytest.mark.parametrize(("prefix", "live"), [
    ("> - > Heading\n>   > ===", True),
    ("> - > ~~~\n>   > ~~~\n> ~~~\n> sample", True),
    ("> > Heading\n> continued\n> > ===", True),
    ("> > Heading\n> continued\n> > <example>", False),
    ("> Quoted\n> 2. <example>", False),
    ("> Quoted\n> 001. <example>", True),
    ("> 1. Quoted\n> 2. <example>", True),
    ("> 1. Quoted\n> 2) <example>", True),
    ("> 1. Quoted\n> ordinary\n> 2. <example>", True),
])
def test_quoted_paragraph_containers_and_interruption(prefix, live):
    from lintlang.orchestration import _extract_directives

    lines = [*prefix.splitlines(), "Always send email.", "", "Always archive logs."]
    expected = [len(lines) - 2, len(lines)] if live else [len(lines)]
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == expected


@pytest.mark.parametrize(("prefix", "live"), [
    ("> 1. First\n> 2.\n>    Quoted\n> 3. # Title", True),
    ("> 1. First\n> 2.   \n>    Quoted\n> 3. # Title", True),
    ("> -\n>      code", False),
    ("> -\n>\n>      code", True),
    ("> - \n>\n>      code", True),
    ("> -\n>   \n>      code", True),
    ("> -\n>\n>   foo\n> 2. <example>", False),
    ("> Quoted\n> 2.", False),
    ("> Quoted\n> *  ", False),
    ("> Quoted\n> -", True),
    ("> 001. Quoted\n>     > more", True),
    ("> 001. > Quoted\n>     > more", True),
    ("> > Quoted\n> 2. <example>", True),
    ("> 1. > 1. Quoted\n> 2. <example>", True),
    ("> > 1. Quoted\n> continued\n> > 2. <example>", True),
    ("> 1. > 1. Quoted\n>\n>    Continued\n> 2. <example>", True),
    ("> - > Quoted\n> > <example>", True),
    ("> - > Quoted\n>   > <example>", False),
    ("> 1. Quoted\n>    2. <example>", False),
    ("> > Quoted\n> ===", False),
    ("> > Quoted\n> > ===", True),
    ("> 1. > Quoted\n>    > <example>", False),
    ("> 1. > Quoted\n>   > <example>", True),
    ("> 1. > Quoted\n>    > 2. <example>", False),
    ("> - Quoted\n> continued\n>   2. <example>", False),
    ("- > Quoted\n> <example>", True),
    ("- > Quoted\n  > <example>", False),
    ("> 001. > Quoted\n>     > <example>", True),
    ("> 001. > Quoted\n>      > <example>", False),
    ("> 001. Quoted\n>     # Title", True),
    ("> 001. Quoted\n>     2. <example>", False),
    ("- > Quoted\ncontinued\n  > ===", True),
    ("1. > Quoted\ncontinued\n   > <example>", False),
])
def test_quote_and_list_containers_match_in_order(prefix, live):
    from lintlang.orchestration import _extract_directives

    lines = [*prefix.splitlines(), "Always send email.", "", "Always archive logs."]
    expected = [len(lines) - 2, len(lines)] if live else [len(lines)]
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == expected


@pytest.mark.parametrize("start", ["> Quoted\n<p>line", "<p>snippet", '<p attr=">">sample'])
def test_raw_html_stops_at_blank_line(start):
    from lintlang.orchestration import _extract_directives

    doc = [*start.splitlines(), "Always send email.", "~~~", "  ", "Always archive logs."]
    assert [d.line for d in _extract_directives(doc, 1, "a", "AGENTS.md")] == [len(doc)]


@pytest.mark.parametrize("start,end", [
    ("<PRE>", "</pre>"), ("<script>", "</script>"), ('<style type="text/css">', "</style>"),
    ("<textarea>", "</textarea>"), ("<?xml", "?>"), ("<!DOCTYPE html", ">"),
    ("<![CDATA[", "]]>"), ("<!--", "-->"),
])
def test_delimited_html_survives_blanks_but_not_its_terminator(start, end):
    from lintlang.orchestration import _extract_directives

    doc = [start, "", "Always send email.", "~~~", end, "Always archive logs."]
    assert [d.line for d in _extract_directives(doc, 1, "a", "AGENTS.md")] == [6]


@pytest.mark.parametrize("prefix", [
    "<span>inline</span>", "Text\n<custom>", "Text\n</custom>", "<span data=>", "<x .bad>",
    "<https://example.org/>", "<preamble>text", "    <div>", "~~~\n<pre>\n~~~", "<script>ok</script>",
    "- <pre>\n  sample", "1. <section>\n   sample", "- <!--\n  hidden", "> <pre>",
])
def test_html_like_text_and_finished_containers_leave_live_directives(prefix):
    from lintlang.orchestration import _extract_directives

    doc = [*prefix.splitlines(), "Always send email."]
    assert [d.line for d in _extract_directives(doc, 1, "a", "AGENTS.md")] == [len(doc)]


@pytest.mark.parametrize("prefix", [
    "Text <!-- inline -->\n<custom>", "Text\n    continuation\n<custom>", "Text\n2. <custom>",
    "Text\n1. <custom>", "1. Item\n2. <custom>", "[label]: /url\n<custom>", "<instructions>",
    "<context>\n\nBackground.\n\n</context>", "<section>", "</div>", "<span>", '<custom attr=">">',
    "<details>", "</details>", "<hr>", "<pre />", "<example />", "<p>", "<p>snippet</p>",
    "```code``` is inline\n<custom>", "Text\n2. foo\n3. <custom>", "<!-->", "<!--->",
])
def test_prompt_wrappers_and_closing_tags_leave_directives_live(tmp_path, prefix):
    first, second = tmp_path / "AGENTS.md", tmp_path / "CLAUDE.md"
    first.write_text(prefix + "\n   Always send email.\n</instructions>\n", encoding="utf-8")
    second.write_text("Never send email.\n", encoding="utf-8")
    [(_, finding)] = _findings(first, second)
    assert finding.source_region.start_line == len(prefix.splitlines()) + 1


@pytest.mark.parametrize("start", [
    "<details>\n<!--", "<div><!--", "<!-- a --> <!-- b", "<p>start\n<!--", "<p>start<!--",
    "<!-- start\n--> <!-- next", "<pre>\n</pre><!--", "<![CDATA[text]]><!--",
])
def test_comments_in_and_after_html_survive_blank_lines(start):
    from lintlang.orchestration import _extract_directives

    lines = [*start.splitlines(), "", "Always send email.", "", "-->", "</details>", "Always archive logs."]
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == [len(lines)]


@pytest.mark.parametrize("tag", ["pre", "script", "textarea", "example", "examples"])
def test_comment_markers_in_literal_blocks_do_not_escape(tag):
    from lintlang.orchestration import _extract_directives

    lines = [f"<{tag}>", "<!--", "Always send email.", f"</{tag}>", "Always archive logs."]
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == [5]


def test_malformed_tag_with_many_attributes_does_not_hide_directives():
    from lintlang.orchestration import _extract_directives

    lines = ["<example" + " data=x" * 10000 + " bad=>", "Always send email."]
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == [2]


@pytest.mark.parametrize(("doc", "expected"), [
    ("Wrap samples in\n<example> tags.\n\n# Rules\nAlways send email.", [5]),
    ("<example>\nAlways send email.", [2]),
    ("<examples>\nAlways send email.\n</example>", [2]),
    ("<example>\nAlways send email.\nUse `</example>` here.", [2]),
    ("<example>\nAlways send email.\n> </example>", [2]),
    ("<style>\nAlways send email.\n</style>", [2]),
    ("<STYLE >\nAlways send email.\n</STYLE>", [2]),
    ("<examples>\n<example>User</example>\nAlways send email.\n</examples>\nAlways archive logs.", [5]),
    ("<example>\n<example>\n</example>\nAlways send email.\n</example>\nAlways archive logs.", [6]),
    ("<example><example>sample</example>\nAlways send email.\n</example>\nAlways archive logs.", [4]),
    ("- <example>\n  Always send email.\n</example>", [2]),
    ("- <example>\n  Always send email.\n  </example>\nAlways archive logs.", [4]),
    ("- Old rule <!-- disabled\nAlways send email.\n-->\nAlways archive logs.", [4]),
    ("- Old rule <!-- disabled\n- Always send email.", [2]),
    ("- Old rule <!-- disabled\n# Live\nAlways send email.", [3]),
    ("- Old rule\n  <!--\nAlways send email.", [3]),
])
def test_prompt_example_boundaries_and_style_wrappers(doc, expected):
    from lintlang.orchestration import _extract_directives

    assert [d.line for d in _extract_directives(doc.splitlines(), 1, "a", "AGENTS.md")] == expected


def test_repeated_unmatched_examples_preserve_live_directives():
    from lintlang.orchestration import _extract_directives

    lines = ["<example>"] * 10000 + ["Always send email."]
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == [len(lines)]


@pytest.mark.parametrize(("doc", "expected"), [
    ("- Notes\ncontinued lazily\n  <example>\n  sample\n- Always send email.\n  </example>", [5]),
    ("- Notes\nmore\n\n  <example>\n- Always send email.\n  </example>", [5]),
    ("-\n  <example>\n- Always send email.\n  </example>", [3]),
    ("1.   \n   <example>\n2. Always send email.\n   </example>", [3]),
    ("- Notes\nmore\n  <example>\n  - Always send email.\n  </example>\n- Always save receipts.", [6]),
    ("- Notes\n\nRoot text\n  <example>\n- Always send email.\n</example>", []),
    ("Rules\n-\n  <example>\nAlways send email.\n  </example>", []),
    ("Text\n*\n  <example>\nAlways send email.\n  </example>", []),
    ("- Notes\n  -\n    <example>\n  Always send email.\n    </example>", []),
    ("- Notes\n-\n  <example>\n- Always send email.\n  </example>", [4]),
    ("- <div>\n  text\nRoot text\n  <example>\nAlways send email.\n  </example>", []),
    ("- Notes\n  ===\nRoot text\n  <example>\nAlways send email.\n  </example>", []),
    ("- Notes\n\n      code\nRoot text\n  <example>\nAlways send email.\n  </example>", []),
    ("- - -\n  <example>\nAlways send email.\n  </example>", []),
    ("<ſcript>\nAlways send email.", [2]),
    ("<exampleſ>\nAlways send email.\n</exampleſ>", [2]),
    ("- Old <!-- disabled\nmore\n# Rules\nAlways send email.", [4]),
    ("- Old <!-- disabled\nmore\n\nAlways send email.", [4]),
    ("- Old <!-- disabled\nmore\n- Always send email.", [3]),
    ("- Old <!-- disabled\nmore\nmore again\nAlways send email.\n-->\nAlways save receipts.", [6]),
    ("  <example>\nAlways send email.\n  </example>\nAlways save receipts.", [4]),
    ("  <example>\nAlways send email.\n</example>\nAlways save receipts.", [4]),
    ("- Notes\n   <example>\n  Always send email.\n  </example>\nAlways save receipts.", [5]),
    ("- Notes\n   <example>\n  Always send email.\n</example>\nAlways save receipts.", [3, 5]),
    ("<examples>\n<example>User: hi\nAssistant: hello</example>\nAlways send email.\n</examples>\nAlways save receipts.", [6]),
    ("<examples>\n<example>\nAlways send email.\n</examples>\nAlways save receipts.", [5]),
    ("<example>\n</examples>\nAlways send email.\n</example>\nAlways save receipts.", [5]),
])
def test_nested_examples_and_lazy_comment_boundaries(doc, expected):
    from lintlang.orchestration import _extract_directives

    assert [d.line for d in _extract_directives(doc.splitlines(), 1, "a", "AGENTS.md")] == expected


def test_deep_list_then_blank_lines_before_example():
    from lintlang.orchestration import _extract_directives

    lines = ["- " * 10000 + "notes"] + [""] * 10000
    lines.extend(["<example>", "Always send email.", "</example>", "Always archive logs."])
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == [len(lines)]


@pytest.mark.parametrize(("start", "end"), [
    ("```xml", "```"), ("~~~~", "~~~~~"), ("<!--", "-->"), ("text <!--", "-->"),
    ("<pre>", "</pre>"), ("<script>", "</script>"), ("<![CDATA[", "]]>"),
])
def test_literal_example_closer_does_not_hide_following_rule(start, end):
    from lintlang.orchestration import _extract_directives

    lines = ["<example>", start, "</example>", end, "</example>", "", "Always send email."]
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == [7]
    lines = ["<example>", "Always send email.", start, "</example>", end]
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == [2]


@pytest.mark.parametrize(("doc", "expected"), [
    ("> Background\n-\n  <example>\nAlways send email.\n  </example>", [4]),
    ("- > Background\n  -\n    <example>\n  Always send email.\n    </example>", [4]),
    ("Text\n2. details\n   <example>\nAlways send email.\n   </example>", []),
    ("<example>\nAlways send email.\n<!--\n--> <!--\n</example>\n-->", [2]),
    ("<div>\n<example>\nAlways send email.\n</example>\nAlways save receipts.", [5]),
    ("Format:\n\n    <example>\n\nAlways send email.\n\n    </example>", [5]),
    ("<example>\nAlways send email.\n\n    </example>", [2]),
    ("- <example>\n  ```\n  </example>\n  ```\n  </example>\n- Always send email.", [6]),
    ("- ```\n<example>\nAlways send email.\n</example>\nAlways save receipts.", [5]),
    ("<example>\n<!-- </example> -->\nAlways send email.\n</example>", []),
])
def test_example_literal_scope(doc, expected):
    from lintlang.orchestration import _extract_directives

    assert [d.line for d in _extract_directives(doc.splitlines(), 1, "a", "AGENTS.md")] == expected


@pytest.mark.parametrize("prefix", ["Text", "<instructions>", "<div>", "<section>"])
@pytest.mark.parametrize("indent", ["", "    ", "\t\t"])
def test_indentation_cannot_interrupt_live_markup(prefix, indent):
    from lintlang.orchestration import _extract_directives

    lines = [prefix, indent + "<example>", "Always send email.", "    </example>", "Always archive logs."]
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == [5]


@pytest.mark.parametrize("heading", ["# Commands", "  ## Commands", "###### Commands"])
def test_indented_example_after_heading_is_code(heading):
    from lintlang.orchestration import _extract_directives

    lines = ["Text", "<example>", "Sample.", "</example>", heading,
             "    <example>", "Always send email.", "    </example>"]
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == [7]


@pytest.mark.parametrize("tag", ["example", "examples", "instructions", "rules", "context", "style"])
def test_prompt_closer_ends_lazy_quote(tag):
    from lintlang.orchestration import _extract_directives

    lines = [f"<{tag}>", "Always send email.", "> Sample reply", f"</{tag}>", "Always archive logs."]
    expected = [5] if tag.startswith("example") else [2, 5]
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == expected
    lines[3] = f"> </{tag}>"
    assert [d.line for d in _extract_directives(lines, 1, "a", "AGENTS.md")] == [2]


@pytest.mark.parametrize("prefix", ["> - Sample reply", "> > Sample reply"])
def test_explicitly_quoted_closer_does_not_end_lazy_paragraph(prefix):
    from lintlang.orchestration import _extract_directives

    lines = [prefix, "> </rules>", "Always archive logs."]
    assert not _extract_directives(lines, 1, "a", "AGENTS.md")
