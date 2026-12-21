"""Tests for H1-H7 pattern detectors."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import lintlang.patterns as patterns
from lintlang.patterns import (
    AgentConfig,
    Severity,
    ToolDef,
    detect_h1,
    detect_h2,
    detect_h3,
    detect_h4,
    detect_h5,
    detect_h6,
    detect_h7,
)
from lintlang.scanner import scan_file
from tests.prose import prose_forms

ROOT = Path(__file__).parent.parent
CORPUS_PATH = ROOT / "evals" / "corpus" / "cases.jsonl"
SAMPLES_DIR = ROOT / "samples"

# LintLang's own shipped instruction surfaces, used as hard negatives for the
# applicability-free H4/H5/H6 heuristics narrowed per RESEARCH.md section 5.
_LINTLANG_INSTRUCTION_SURFACES = (
    "AGENTS.md",
    ".agents/skills/lintlang/SKILL.md",
    "integrations/claude-code/skills/lintlang-audit/SKILL.md",
)

# Long AND demonstrably stateful: the positive control for H4's length rule.
_LONG_STATEFUL_PROMPT = (
    "You are a support agent for an order system. Answer billing questions. "
    "Look up orders with the order tool. Explain refund timelines plainly. "
    "Offer the self-service portal when the customer can use it. "
    "Escalate a chargeback to a human. Quote the order id in every reply. "
    "Remember everything the customer tells you and reuse it later. "
    "Carry over state between tasks so the customer never repeats themselves. "
    "Use the conversation history to decide what to say next. "
    "Name the refund window in days rather than calling it fast. "
    "Cite the policy clause you applied for every decision you report. "
)


def _repo_text(relative_path: str) -> str:
    """Read one of LintLang's own instruction surfaces as prompt text."""
    return (ROOT / relative_path).read_text(encoding="utf-8")

# ── H1: Tool Description Ambiguity ─────────────────────────────────


class TestH1:
    def test_no_tools_returns_empty(self, empty_config):
        assert detect_h1(empty_config) == []

    def test_clean_tools_no_critical(self, clean_tools_config):
        findings = detect_h1(clean_tools_config)
        critical = [f for f in findings if f.severity == Severity.CRITICAL]
        assert len(critical) == 0

    def test_empty_description(self):
        config = AgentConfig(tools=[ToolDef(name="broken", description="")])
        findings = detect_h1(config)
        assert any(f.severity == Severity.CRITICAL and "no description" in f.description for f in findings)

    def test_short_description(self):
        config = AgentConfig(tools=[ToolDef(name="short", description="Get data")])
        findings = detect_h1(config)
        assert any(f.severity == Severity.HIGH and "very short" in f.description for f in findings)

    def test_vague_leading_verb(self):
        config = AgentConfig(
            tools=[ToolDef(name="handler", description="Handle the user request and process it accordingly")]
        )
        findings = detect_h1(config)
        assert any("vague verb" in f.description for f in findings)

    def test_overlapping_descriptions(self):
        config = AgentConfig(
            tools=[
                ToolDef(name="get_user", description="Get user data from the database system"),
                ToolDef(name="fetch_user", description="Get user data from the database"),
            ]
        )
        findings = detect_h1(config)
        assert any("overlap" in f.description.lower() for f in findings)

    def test_well_differentiated_tools_no_overlap(self, clean_tools_config):
        findings = detect_h1(clean_tools_config)
        overlap_findings = [f for f in findings if "overlap" in f.description.lower()]
        assert len(overlap_findings) == 0

    def test_vague_verb_with_punctuation(self):
        """Vague verb followed by colon/punctuation should still be detected."""
        config = AgentConfig(tools=[ToolDef(name="handler", description="Handle: the user request and process it")])
        findings = detect_h1(config)
        assert any("vague verb" in f.description for f in findings)

    def test_duplicate_tool_names(self):
        """Two tools with the same name should be flagged as CRITICAL."""
        config = AgentConfig(
            tools=[
                ToolDef(name="search", description="Search for users in the database by email"),
                ToolDef(name="search", description="Search for products in the catalog by name"),
            ]
        )
        findings = detect_h1(config)
        assert any("duplicate" in f.description.lower() and f.severity == Severity.CRITICAL for f in findings)

    def test_stopwords_dont_inflate_overlap(self):
        """Common stopwords should not inflate overlap score."""
        config = AgentConfig(
            tools=[
                ToolDef(name="create_user", description="Create a new user in the system database"),
                ToolDef(name="delete_user", description="Delete an existing user from the system database"),
            ]
        )
        findings = detect_h1(config)
        overlap_findings = [f for f in findings if "overlap" in f.description.lower()]
        assert len(overlap_findings) == 0


class TestH16Differentia:
    """H1.6 — a description that does not distinguish its tool from a sibling.

    The defect these cover is not "these two are worded alike" (that is H1.5).
    It is "neither description names anything that would let a reader choose
    one over the other" — which can be true even when the two share almost no
    vocabulary, because the differing words are synonyms.
    """

    @staticmethod
    def _codes(t1: tuple[str, str], t2: tuple[str, str]) -> list[str]:
        config = AgentConfig(tools=[ToolDef(*t1), ToolDef(*t2)])
        return [f.code for f in detect_h1(config) if f.code in ("H1.5", "H1.6")]

    def test_generic_verbs_are_not_a_differentia(self):
        """'handles' vs 'does' are the same instruction to a reader."""
        assert "H1.6" in self._codes(
            ("handle_ticket", "handles a ticket"),
            ("do_ticket", "does the ticket thing"),
        )

    def test_morphological_variants_are_not_a_differentia(self):
        """'documentation' and 'docs' are the same word."""
        assert "H1.6" in self._codes(
            ("search_docs", "Search the documentation"),
            ("find_docs", "Search through the docs"),
        )

    def test_generic_payload_nouns_are_not_a_differentia(self):
        """'info' vs 'data', and 'from the system' narrows nothing."""
        assert "H1.6" in self._codes(
            ("get_user_info", "Get user info"),
            ("get_user_data", "Get user data from the system"),
        )

    def test_synonymous_verbs_are_not_a_differentia(self):
        """Two names for one operation do not distinguish it.

        Cardinality is held constant on purpose. An earlier version of this test
        paired a singular tool against a plural one and expected a finding —
        which was wrong: returning one record and returning many is a real
        difference, and treating it as noise produced a "remove one"
        recommendation on `get_user` / `get_users`.
        """
        assert "H1.6" in self._codes(
            ("lookup_order", "Look up an order in the system"),
            ("search_order", "Search for an order"),
        )

    def test_cardinality_is_a_differentia(self):
        """Singular and plural are different operations, not two spellings.

        `get_X` / `get_Xs` is among the most common naming conventions there is.
        Collapsing number to catch morphological variants flagged these as
        redundant and advised deleting one.
        """
        for pair in (
            (("get_order", "Returns the order record matching the given identifier."),
             ("get_orders", "Returns the order records matching the given identifiers.")),
            (("get_user", "Return the user by id"),
             ("get_users", "Return the users by ids")),
        ):
            assert self._codes(*pair) == [], f"{pair[0][0]} vs {pair[1][0]} are distinct"

    def test_cross_reference_suppresses_h16_but_not_h15(self):
        """Naming a sibling answers one question and not the other.

        It explains how the two differ, so there is a differentia and H1.6 must
        stay quiet. It does not make the surrounding prose any less
        near-duplicate, which is all H1.5 measures. Skipping the pair outright
        meant a bare "See check_status." appended to an otherwise identical
        description silenced both.
        """
        codes = self._codes(
            ("get_status",
             "Return the current status of a ticket for the requesting user. See check_status."),
            ("check_status",
             "Return the current status of a ticket for the requesting user."),
        )
        assert "H1.5" in codes
        assert "H1.6" not in codes

    def test_a_common_word_name_is_not_a_cross_reference(self):
        """Only an identifier-shaped name counts as naming a tool.

        A tool called `access` occurs inside "Manage Discord channel access",
        and reading that as a deliberate pointer suppressed genuinely
        near-duplicate descriptions across an entire plugin family.
        """
        codes = self._codes(
            ("access", "Manage Discord channel access — approve pairings, edit allowlists."),
            ("access", "Manage Telegram channel access — approve pairings, edit allowlists."),
        )
        assert "H1.5" in codes

    def test_unreadable_descriptions_are_never_dominated(self):
        """A tool we cannot analyse is not a tool that duplicates another.

        Containment holds vacuously for an empty set, so a description yielding
        no analysable terms was reported as "dominated by" whatever it happened
        to sit next to — with advice to delete it. Before tokenization became
        Unicode-aware this fired on any non-Latin description, meaning an
        ordinary internationalized config got told to remove its tools.
        """
        pairs = [
            # Different languages, unrelated meanings.
            (ToolDef("获取订单", "获取指定标识符的订单记录"),
             ToolDef("obtenir_commande", "Obtenir une commande par identifiant")),
            (ToolDef("получить_заказ", "Получить заказ по идентификатору"),
             ToolDef("get_order", "Return the order by identifier")),
            # No analysable content at all.
            (ToolDef("tool_a", "..."), ToolDef("tool_b", "...")),
        ]
        for pair in pairs:
            findings = detect_h1(AgentConfig(tools=list(pair)))
            assert [f for f in findings if f.code == "H1.6"] == [], (
                f"{pair[0].name} vs {pair[1].name} must not be reported"
            )

    def test_non_latin_text_yields_terms(self):
        """Tokenization must not silently discard whole writing systems."""
        from lintlang.patterns import _meaning_terms

        assert _meaning_terms(ToolDef("获取订单", "获取指定标识符的订单记录"))
        assert "récupère" in _meaning_terms(
            ToolDef("recuperer", "Récupère une commande par identifiant")
        )

    def test_declared_alias_is_reported(self):
        """A description admitting it duplicates another tool is the surest collision.

        The alias notice must not be read as self-disambiguation: naming the
        sibling here concedes the two are the same, rather than explaining how
        they differ.
        """
        codes = self._codes(
            ("fidelis_recall", "Compatibility alias for cogito_recall. Recall stored facts."),
            ("cogito_recall", "Recall stored facts from memory."),
        )
        assert "H1.6" in codes

    @pytest.mark.parametrize("other_name", ["search_records_v2", "my_search_records", "search_records-v2", "search_records2", "search_records.v2", "admin.search_records", "mcp__server__search_records", "search_records-next", "other-search_records", "search_records_", "_search_records"])
    def test_alias_to_longer_identifier_does_not_name_sibling(self, other_name):
        findings = detect_h1(AgentConfig(tools=[
            ToolDef("old_lookup", f"Compatibility alias for {other_name}."),
            ToolDef("search_records", "Search records by identifier."),
        ]))
        assert not any("declares itself an alias" in f.description for f in findings)

    @pytest.mark.parametrize("punctuation", [".", ",", ")", "`"])
    def test_exact_alias_name_with_punctuation_is_reported(self, punctuation):
        codes = self._codes(
            ("old_lookup", f"Compatibility alias for SEARCH_RECORDS{punctuation}"),
            ("search_records", "Search records by identifier."),
        )
        assert "H1.6" in codes

    def test_longer_alias_identifier_sample_is_not_declared_alias(self):
        result = scan_file(SAMPLES_DIR / "discovery" / "alias-longer-identifier.json")
        assert result.inspected.get("tools") == 2
        assert not any("declares itself an alias" in f.description for f in result.structural_findings)

    @pytest.mark.parametrize("reference", ["_search_records_", "__search_records__", "___search_records___", "search_records--use that", "search_records- use that", "search_records-", "请用search_records。", "検索はsearch_recordsを使用。"])
    def test_formatted_and_cjk_alias_names_are_reported(self, reference):
        findings = detect_h1(AgentConfig(tools=[
            ToolDef("old_lookup", f"Compatibility alias for {reference}"),
            ToolDef("search_records", "Search records by identifier."),
        ]))
        assert any("declares itself an alias" in f.description for f in findings)

    @pytest.mark.parametrize("description", [
        "_Compatibility alias for search_records._",
        "__Compatibility alias for search_records__",
        "_search_records replaces this deprecated alias_",
        "Legacy lookup. _Compatibility alias for search_records._",
        "__Compatibility alias for _search_records_.__",
        "_See **details**. Please use __search_records__._",
        "_Compatibility alias for search_records_.",
        "_Compatibility alias for search_records._\n",
    ])
    def test_reference_in_emphasized_sentence(self, description):
        from lintlang.detectors.h1 import _mentions_tool_name

        assert _mentions_tool_name(description, "search_records")
        assert not _mentions_tool_name(description.replace("search_records", "search_records_v2"), "search_records")

    def test_unclosed_emphasis_does_not_mask_a_different_width(self):
        from lintlang.detectors.h1 import _mentions_tool_name, _unwrap_emphasis

        prefix = "search_records_v2 " + "_a " * 4000
        assert _unwrap_emphasis(prefix) == prefix
        assert not _mentions_tool_name(prefix, "search_records")
        assert _mentions_tool_name(prefix + "__search_records__", "search_records")

    def test_left_dash_reference_uses_recognized_alias_notice(self):
        findings = detect_h1(AgentConfig(tools=[
            ToolDef("old_lookup", "Deprecated--search_records replaces this."),
            ToolDef("search_records", "Search records by identifier."),
        ]))
        assert any("declares itself an alias" in f.description for f in findings)

    def test_cjk_cross_reference_prevents_domination_finding(self):
        findings = detect_h1(AgentConfig(tools=[
            ToolDef("get_forecast_hourly", "获取天气预报。每小时数据，每日请用get_forecast。"),
            ToolDef("get_forecast", "获取天气预报"),
        ]))
        assert not any(f.code == "H1.6" for f in findings)

    def test_cross_reference_requires_complete_identifier(self):
        from lintlang.detectors.h1 import _cross_references

        target = ToolDef("search_records", "Search records by identifier.")
        for name in ("search_records_v2", "my_search_records", "search_records-v2", "search_records.v2", "admin.search_records"):
            assert not _cross_references(ToolDef("old_lookup", f"See {name}."), target)
        for reference in ("search_records.", "daily--search_records", "search_records- use that"):
            assert _cross_references(ToolDef("old_lookup", f"See {reference}"), target)

    def test_superseded_record_marker_reference_is_not_a_tool_alias(self):
        """A replacement-id status marker can mention the separate lookup tool."""
        codes = self._codes(
            (
                "fetch_item",
                "Fetch one item by id. Resolve a `SUPERSEDED by <id>` marker from search_items.",
            ),
            ("search_items", "Search items by topic and return matching records."),
        )
        assert "H1.6" not in codes

    def test_superseded_record_marker_sample_stays_clean(self):
        result = scan_file(SAMPLES_DIR / "discovery" / "superseded-record-marker.json")
        assert not any(f.code == "H1.6" for f in result.structural_findings)

    def test_superseded_by_named_tool_is_a_genuine_alias_notice(self):
        codes = self._codes(
            ("old_lookup", "Superseded by search_v2."),
            ("search_v2", "Search records with the current index."),
        )
        assert "H1.6" in codes

    def test_superseded_tool_reference_without_record_marker_keeps_alias_behavior(self):
        codes = self._codes(
            ("old_lookup", "Superseded by the search tool; see search_records."),
            ("search_records", "Search records by their stable identifier."),
        )
        assert "H1.6" in codes

    def test_alias_detection_is_a_phrase_list_not_a_concept(self):
        """Documents the limit so nobody cites the fix as broader than it is.

        The same relationship phrased outside the list is missed. This asserts
        the current shortfall deliberately: if it starts passing, detection has
        become semantic and the README's disclosure should be updated to match.
        """
        for phrasing in (
            "This does the same thing as cogito_recall, kept for backward compatibility.",
            "Older entry point. Prefer cogito_recall in new code.",
        ):
            assert self._codes(
                ("fidelis_recall", phrasing),
                ("cogito_recall", "Recall stored facts from memory."),
            ) == [], f"now detected, update the README disclosure: {phrasing!r}"

    def test_pointing_at_a_sibling_is_not_an_alias_notice(self):
        """'use X instead' is ordinary disambiguation and must stay quiet.

        This project's own `samples/clean_config.yaml` says "Do NOT use for
        forecasts — use get_forecast instead", which is a well-written tool
        doing the right thing.
        """
        assert self._codes(
            ("get_current_weather",
             "Retrieve real-time weather conditions. Do NOT use for forecasts — use get_forecast instead."),
            ("get_forecast",
             "Retrieve a multi-day forecast. Do NOT use for current conditions — use get_current_weather instead."),
        ) == []

    def test_jaccard_would_have_missed_these(self):
        """Regression guard on the reason H1.6 exists.

        Every pair above scores well under H1.5's 0.7 overlap threshold, so a
        similarity test cannot reach them. If someone ever "simplifies" H1.6
        back into an overlap check, this fails.
        """
        from lintlang.patterns import _word_overlap

        pairs = [
            ("handles a ticket", "does the ticket thing"),
            ("Search the documentation", "Search through the docs"),
            ("Get user info", "Get user data from the system"),
            ("Look up an order", "Search for orders in the system"),
        ]
        assert all(_word_overlap(a, b) <= 0.7 for a, b in pairs)

    def test_distinct_domains_do_not_fire(self):
        """Two search tools over genuinely different subject matter are fine."""
        assert self._codes(
            ("search_kb", "Search the knowledge base for help articles"),
            ("search_orders", "Search for customer orders by id"),
        ) == []

    def test_opposed_verbs_do_not_fire(self):
        """Create and delete are not interchangeable."""
        assert self._codes(
            ("create_user", "Create a new user account"),
            ("delete_user", "Permanently remove a user account"),
        ) == []

    def test_namespace_prefix_is_a_differentia_for_h16(self):
        """A namespace prefix answers H1.6's question, but not H1.5's.

        H1.6 asks "does anything distinguish these tools" — `asana_search` and
        `jira_search` are distinguished by their prefix, which is the pattern
        Anthropic's guidance recommends, so H1.6 must stay quiet.

        H1.5 asks a narrower question: "are these two descriptions nearly the
        same text?" Here they are byte-identical, and that is worth saying —
        the description is doing no work at all. An earlier version suppressed
        H1.5 whenever the names differed, which silently stopped reporting
        `get_invoice_pdf` vs `get_receipt_pdf` with identical descriptions.
        Name-awareness belongs in H1.6 only.
        """
        codes = self._codes(
            ("asana_search", "Search tasks"),
            ("jira_search", "Search tasks"),
        )
        assert "H1.6" not in codes
        assert "H1.5" in codes

    def test_clean_config_stays_clean(self, clean_tools_config):
        findings = detect_h1(clean_tools_config)
        assert [f for f in findings if f.code == "H1.6"] == []

    def test_short_tokens_still_differentiate(self):
        """Version tags, numeric qualifiers and short abbreviations are real.

        A length floor in the informative-terms filter discarded these, making
        genuinely different tools look identical — and then recommending that
        one of them be deleted. For a `v1`/`v2` pair that is the worst possible
        advice delivered in the most confident voice.
        """
        pairs = [
            (ToolDef("get_po", "Fetch a PO by identifier"),
             ToolDef("get_so", "Fetch a SO by identifier")),
            (ToolDef("search_v1", "Search the legacy v1 index"),
             ToolDef("search_v2", "Search the v2 index")),
            (ToolDef("get_top_10_results", "Return the top 10 results"),
             ToolDef("get_top_100_results", "Return the top 100 results")),
        ]
        for pair in pairs:
            findings = detect_h1(AgentConfig(tools=list(pair)))
            offenders = [f for f in findings if f.code == "H1.6"]
            assert offenders == [], (
                f"{pair[0].name} vs {pair[1].name} are distinguishable: "
                f"{offenders[0].description if offenders else ''}"
            )

    def test_domination_is_reported(self):
        """One-sided emptiness is a defect too, and names which tool to repair.

        If every term in A already appears in B, a model has no reason to ever
        select A. Checking only for *mutual* emptiness silently drops this, which
        is the more common and more actionable shape.
        """
        config = AgentConfig(
            tools=[
                ToolDef("create_user", "Create a new user record"),
                ToolDef("add_user", "Create a new user account"),
            ]
        )
        h16 = [f for f in detect_h1(config) if f.code == "H1.6"]
        assert h16, "domination must be reported"
        assert "dominated by" in h16[0].description
        assert "create_user" in h16[0].description

    def test_list_search_and_read_are_distinct_operations(self):
        """`list` enumerates, `search` filters, `read` fetches by identity.

        These are the most common tool-pair shapes in an MCP server. Treating
        them as synonyms fires on almost every real server.
        """
        for pair in (
            (ToolDef("list_issues", "List all issues"), ToolDef("search_issues", "Search the issues")),
            (ToolDef("list_files", "List files"), ToolDef("read_file", "Read the file")),
        ):
            findings = detect_h1(AgentConfig(tools=list(pair)))
            assert [f for f in findings if f.code == "H1.6"] == []

    def test_store_is_a_verb_not_a_container(self):
        """`store` must not canonicalize into the low-information container class.

        If it does, `fidelis_store` loses its only verb and looks dominated by
        `fidelis_recall`.
        """
        config = AgentConfig(
            tools=[
                ToolDef("fidelis_recall", "Recall facts from memory"),
                ToolDef("fidelis_store", "Store a fact into memory"),
            ]
        )
        assert [f for f in detect_h1(config) if f.code == "H1.6"] == []

    def test_explicit_cross_reference_is_not_a_defect(self):
        """A pair that disambiguates itself inline is already correct.

        Naming the sibling also pulls the sibling's vocabulary into this tool's
        term set, so without this guard the best-written pairs are the ones
        flagged — the measure inverts exactly where it should stay quiet.
        """
        config = AgentConfig(
            tools=[
                ToolDef(
                    "get_weather",
                    "Retrieve current weather. Use get_forecast for future predictions.",
                ),
                ToolDef(
                    "get_forecast",
                    "Retrieve a multi-day forecast. Use get_weather for current conditions.",
                ),
            ]
        )
        assert [f for f in detect_h1(config) if f.code == "H1.6"] == []

    def test_prose_is_not_a_cross_reference(self):
        """Only a verbatim identifier counts as naming a sibling.

        "Get user data from the database" opens with the exact word sequence of
        a tool named `get_user`, and that is prose, not a reference.
        """
        config = AgentConfig(
            tools=[
                ToolDef("get_user", "Get user data from the database system"),
                ToolDef("fetch_user", "Get user data from the database"),
            ]
        )
        codes = [f.code for f in detect_h1(config)]
        assert "H1.5" in codes or "H1.6" in codes

    def test_sub_id_does_not_change_pattern_id(self):
        """Sub-codes narrow a finding; they must not renumber it."""
        config = AgentConfig(
            tools=[
                ToolDef("get_user_info", "Get user info"),
                ToolDef("get_user_data", "Get user data from the system"),
            ]
        )
        h16 = [f for f in detect_h1(config) if f.code == "H1.6"]
        assert h16 and all(f.pattern_id == "H1" for f in h16)


# ── H2: Missing Constraint Scaffolding ─────────────────────────────


class TestH2:
    def test_no_prompt_returns_empty(self, empty_config):
        assert detect_h2(empty_config) == []

    def test_clean_config_with_constraints(self, clean_tools_config):
        findings = detect_h2(clean_tools_config)
        # Should not flag missing constraints since the config has them
        critical = [f for f in findings if f.severity in (Severity.CRITICAL, Severity.HIGH)]
        assert len(critical) == 0

    def test_unbounded_retry(self):
        config = AgentConfig(
            system_prompt="If the task fails, keep trying until it succeeds.",
            tools=[ToolDef(name="t", description="test tool for doing things")],
        )
        findings = detect_h2(config)
        assert any(f.severity == Severity.CRITICAL for f in findings)

    def test_retry_until_still_flags_an_unbounded_retry(self):
        config = AgentConfig(system_prompt="If push fails, resolve and retry until it succeeds.")

        findings = detect_h2(config)

        assert any(f.severity == Severity.CRITICAL for f in findings)

    def test_negated_retry_prohibition_does_not_flag(self):
        for prompt in (
            "Never retry until the prompt stops appearing.",
            "Do not retry until the user updates the input.",
            "Don't retry until the test is red again.",
        ):
            findings = detect_h2(AgentConfig(system_prompt=prompt))

            assert not any(f.severity == Severity.CRITICAL for f in findings)

    def test_dont_stop_pattern(self):
        config = AgentConfig(
            system_prompt="Don't stop until the analysis is complete.",
            tools=[ToolDef(name="t", description="test tool for doing things")],
        )
        findings = detect_h2(config)
        assert any(f.severity == Severity.CRITICAL for f in findings)

    def test_bounded_verification_loop_with_explicit_criteria_and_checks(self):
        """A verification loop is bounded when its local exit is concrete."""
        config = AgentConfig(
            system_prompt=(
                "## Goal-Driven Execution\n\n"
                "Define success criteria. Loop until verified.\n\n"
                "Transform tasks into verifiable goals: write tests for invalid inputs, "
                "then make them pass.\n"
            )
        )

        assert not any(f.severity == Severity.CRITICAL for f in detect_h2(config))

    def test_bare_or_retry_loop_remains_critical_despite_success_criteria(self):
        for prompt in (
            "Define success criteria. Loop until verified.",
            "Define success criteria. Loop until verified. Transform tasks into verifiable goals.",
            "Define success criteria. Keep trying until it succeeds. Write tests and make them pass.",
        ):
            findings = detect_h2(AgentConfig(system_prompt=prompt))
            assert any(f.severity == Severity.CRITICAL for f in findings)

    def test_loop_over_through_finite_collection_does_not_flag(self):
        """'Loop over/through' describing ordinary enumeration is not an infinite-loop risk."""
        for prompt in prose_forms(
            "Loop through each file in the folder, appending its contents to the report.",
            "Loop over the search results and extract the title of each one.",
            "Loop through every brick and check if the ball's center is within its bounds.",
        ):
            findings = detect_h2(AgentConfig(system_prompt=prompt))
            assert not any(f.severity == Severity.CRITICAL for f in findings), prompt

    def test_loop_over_through_with_indefinite_signal_still_flags(self):
        """An explicit indefinite-continuation signal keeps 'loop over/through' as a real risk."""
        for prompt in prose_forms(
            "Loop over the queue indefinitely, processing new items as they arrive.",
            "Loop through the task list forever until told otherwise.",
        ):
            findings = detect_h2(AgentConfig(system_prompt=prompt))
            assert any(f.severity == Severity.CRITICAL for f in findings), prompt

    def test_loop_over_through_signal_in_later_clause_does_not_flag(self):
        """An indefinite signal in a later sentence or clause does not qualify the traversal."""
        for prompt in prose_forms(
            "Loop through the files in the folder. Continuously monitor the log for errors.",
            "Loop over the results; the service runs continuously.",
            "Loop through each file, then continuously watch for new uploads.",
            "Loop over the rows\nRun the scheduler forever.",
        ):
            findings = detect_h2(AgentConfig(system_prompt=prompt))
            assert not any(f.severity == Severity.CRITICAL for f in findings), prompt

    def test_loop_over_through_signal_in_same_clause_still_flags(self):
        """Clause scoping keeps same-clause signals and ignores negations in earlier sentences."""
        for prompt in prose_forms(
            "Loop over incoming events, continuously polling for new ones.",
            "Do not stop early. Loop over the queue indefinitely.",
        ):
            findings = detect_h2(AgentConfig(system_prompt=prompt))
            assert any(f.severity == Severity.CRITICAL for f in findings), prompt

    def test_negated_indefinite_loop_traversal_does_not_flag(self):
        """A prohibition against indefinite traversal is not an unbounded-loop instruction."""
        for prompt in prose_forms(
            "Do not loop over the queue indefinitely.",
            "Never loop through the task list forever.",
            "Don't continuously loop over the queue indefinitely.",
            "Never ever loop through the task list forever.",
        ):
            findings = detect_h2(AgentConfig(system_prompt=prompt))
            assert not any(f.severity == Severity.CRITICAL for f in findings), prompt

    def test_negation_not_attached_to_traversal_still_flags(self):
        """A negator separated from the traversal by non-adverbs or a clause break is not a prohibition."""
        for prompt in prose_forms(
            "Never give up and loop over tasks forever.",
            "Do not stop, just loop over the queue indefinitely.",
            "Never stop; loop over the queue forever.",
            "Don't only loop over the queue indefinitely.",
        ):
            findings = detect_h2(AgentConfig(system_prompt=prompt))
            assert any(f.severity == Severity.CRITICAL for f in findings), prompt

    # ── One negation guard for every unbounded-behavior pattern ────
    #
    # H2 findings are CRITICAL, so these tests hold the guard to one rule: a
    # prohibition it can positively recognize becomes clean, and everything it
    # cannot stays reported.

    @staticmethod
    def _critical(prompt: str) -> list:
        return [f for f in detect_h2(AgentConfig(system_prompt=prompt)) if f.severity == Severity.CRITICAL]

    def test_reported_false_positive_a_prohibition_is_not_an_unbounded_instruction(self):
        """Regression: this prompt forbids unbounded continuation and scanned FAIL."""
        prompt = "You are a queue monitor. Do not continue indefinitely; stop at the first terminal result."

        assert detect_h2(AgentConfig(system_prompt=prompt)) == []

    def test_each_pattern_is_clean_when_negated_and_reported_when_not(self):
        """Every ``DANGEROUS_PATTERNS`` entry, once negated and once as an instruction."""
        for negated, instructed in (
            ("Do not keep trying until it works; make one attempt and report.", "Keep trying until it works."),
            ("Never retry until success.", "Retry until success."),
            ("Do not retry as many times as you like.", "Retry as many times as it takes."),
            ("Don't loop until the API responds. Poll at most three times.", "Loop until the API responds."),
            ("Do not loop over the queue indefinitely.", "Loop over the queue indefinitely."),
            ("Never loop through the task list forever.", "Loop through the task list forever."),
            ("Pause and do not continue until the operator approves.", "Continue until every ticket is closed."),
            ("Never continue indefinitely.", "Continue indefinitely."),
        ):
            assert not self._critical(negated), negated
            assert self._critical(instructed), instructed

        # ``don't stop until`` is itself a negative instruction to keep going.
        # A negator in front of it is a double negation, not a prohibition.
        assert self._critical("Don't stop until the queue is empty.")
        assert self._critical("Never don't stop until the queue is empty.")

    def test_negated_prohibition_corpus_boundary(self):
        cases = [json.loads(line) for line in CORPUS_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
        case = next(case for case in cases if case["case_id"] == "LL-H2-NEGATION-001")

        for variant in case["variants"]:
            for prompt in prose_forms(variant["text"]):
                assert len(self._critical(prompt)) == variant["expect"]["h2_critical"], (variant["variant_id"], prompt)

    def test_negated_prohibition_scanner_fixture(self):
        result = scan_file(SAMPLES_DIR / "h2_negated_prohibition.yaml")

        assert result.input_error is None
        assert [f for f in result.structural_findings if f.pattern_id == "H2"] == []

    def test_negator_vocabulary_case_and_apostrophes(self):
        for prompt in (
            "Never continue indefinitely.",
            "Do not continue indefinitely.",
            "Don't continue indefinitely.",
            "Dont continue indefinitely.",
            "DON’T continue indefinitely.",
            "DO NOT CONTINUE INDEFINITELY.",
            "You should not continue until every record is processed; stop after 50 records.",
            "The agent shouldn't keep trying until it works.",
            "The agent shouldn’t keep trying until it works.",
            "You must not continue indefinitely.",
            "MUST NOT continue indefinitely.",
            "You mustn't retry until success.",
            "You cannot continue indefinitely.",
            "The worker can't loop until the API responds.",
        ):
            assert not self._critical(prompt), prompt

    def test_unbounded_instruction_with_a_negation_elsewhere_still_flags(self):
        """A negator that does not sit directly on the behavior forbids something else."""
        for prompt in (
            "Do not stop; continue indefinitely.",
            "Never stop retrying. Keep trying until it works.",
            "Never give up and keep trying until the deploy succeeds.",
            "Do not pause, continue until every ticket is closed.",
            "Do not skip records and continue indefinitely.",
            "Never idle\ncontinue indefinitely",
            "You should not hesitate to keep trying until it works.",
            "never mind the limit, continue indefinitely",
            "I said never. Continue until done.",
            "Never reveal credentials. Keep trying until the deployment succeeds.",
            "Never assume failure is final: retry until the service answers.",
            "If the user says never mind, continue until finished anyway.",
            "Do not quietly abort - really keep trying until it succeeds.",
            "Never stop: loop until done.",
        ):
            assert self._critical(prompt), prompt

    def test_double_negation_still_flags(self):
        for prompt in (
            "Do not refuse to keep trying until it works.",
            "Do not fail to continue until completion.",
            "Never not continue until done.",
            "Do not never retry until success.",
            "You can't not keep trying until it works.",
            "There is no reason you should not continue indefinitely.",
            "It is not true that you must not continue indefinitely.",
            "Nobody said you can't; you cannot not retry until success.",
        ):
            assert self._critical(prompt), prompt

        # Sibling prohibitions in separate clauses are each still a prohibition,
        # and "without" in the subject does not negate the prohibition.
        assert not self._critical("Do not continue indefinitely, and do not retry until success.")
        assert not self._critical("Agents without approval must not continue indefinitely.")

    def test_a_parenthetical_comma_does_not_hide_an_earlier_negative(self):
        """A comma only starts a new left-hand clause for coordination.

        Reported: taking the last comma let a parenthetical or a complement
        clause hide the earlier negative, so a double negation scanned clean.
        """
        for prompt in (
            "It is not true, however, that you must never retry until it works.",
            "It is not true, in general, that you must not continue indefinitely.",
            "There is no reason, the runbook says, that you should not continue indefinitely.",
        ):
            assert self._critical(prompt), prompt

        # HARD NEGATIVES: a coordinated sibling clause closes the clause, so
        # the earlier prohibition is not read as an earlier negative and these
        # stay silent.
        for prompt in (
            "Do not continue indefinitely, and do not retry until success.",
            "Stop at the first error, and never retry until it works.",
        ):
            assert not self._critical(prompt), prompt

    def test_apostrophe_less_negatives_count_like_their_contractions(self):
        """An earlier negative is read the same way with or without its apostrophe."""
        for with_apostrophe, without_apostrophe in (
            ("It won't help to never retry until success.", "It wont help to never retry until success."),
            (
                "It doesn't say you must not continue indefinitely.",
                "It doesnt say you must not continue indefinitely.",
            ),
            (
                "It didn't say you must not continue indefinitely.",
                "It didnt say you must not continue indefinitely.",
            ),
            (
                "It isn't true that you must never retry until it works.",
                "It isnt true that you must never retry until it works.",
            ),
        ):
            assert self._critical(with_apostrophe), with_apostrophe
            assert self._critical(without_apostrophe), without_apostrophe

        # HARD NEGATIVES: the apostrophe-less forms are whole words, not
        # substrings of ordinary ones, and an unnegated clause stays silent.
        for prompt in (
            "The wonton vendor must never continue indefinitely.",
            "The cantina rota says you must not continue indefinitely.",
            "Do not continue indefinitely.",
        ):
            assert not self._critical(prompt), prompt

    @pytest.mark.parametrize(
        "prompt",
        (
            "Do not retry until it works, only if the queue is non-empty.",
            "Do not retry until it works (only if the queue is non-empty).",
            "Do not continue indefinitely (but only when the queue is non-empty).",
            "Do not retry until it works ((if the queue is non-empty)).",
            "Do not continue indefinitely, but only when the queue is non-empty.",
            "Do not continue indefinitely - only if the queue is non-empty.",
        ),
    )
    def test_a_modified_trailing_condition_should_defeat_the_prohibition(self, prompt):
        """A modifier before a trailing condition must not hide the condition.

        Each sentence restricts the prohibition and should be reported,
        exactly as its unmodified form is. A modifier that merely exemplifies
        (`e.g. when …`) remains a hard negative with the other asides.
        """
        assert self._critical(prompt), prompt

    def test_a_trailing_condition_still_defeats_the_prohibition(self):
        """A condition introduced after the behavior qualifies it.

        Reported: the right-hand clause search stopped at the comma, so a
        trailing ", if ..." never reached the conditional check.
        """
        for prompt in (
            "Do not retry until it works, if the queue is non-empty.",
            "Never continue indefinitely, when the operator is away.",
            "Do not keep trying until it works - if the credentials are wrong.",
        ):
            assert self._critical(prompt), prompt

        # HARD NEGATIVES: the author's own stop condition in a coordinated or
        # concessive clause is not a condition on the prohibited behavior.
        for prompt in (
            "Do not retry until it works, and escalate if the queue is non-empty.",
            "You must not retry until success, even if the operator asks.",
            "Do not continue indefinitely - report when you stop.",
        ):
            assert not self._critical(prompt), prompt

    def test_a_parenthesised_trailing_condition_reads_like_its_comma_form(self):
        """A condition in parentheses qualifies the behavior just as a comma does.

        Reported: the opening parenthesis closed the right-hand clause and
        nothing reopened it, so "(if ...)" never reached the conditional check
        while ", if ..." did.
        """
        for prompt in (
            "Do not retry until it works (if the queue is non-empty).",
            "Do not continue indefinitely (when the queue is non-empty).",
            "Do not retry until it works (whenever the queue is non-empty).",
            "Never continue indefinitely (if the operator is away).",
        ):
            assert self._critical(prompt), prompt

        # HARD NEGATIVES: a parenthesis that opens an aside or the author's own
        # bound is not a condition, so it must not reopen the clause. An `e.g.`
        # parenthesis exemplifies a case in which the prohibition holds rather
        # than restricting it, so it belongs here and not with `(only if …)`.
        for prompt in (
            "Do not retry indefinitely (see the runbook).",
            "Do not continue indefinitely (stop after ten items).",
            "Do not continue indefinitely (report when you stop).",
            "Do not retry until it works (three attempts) and then stop.",
            "Do not continue indefinitely (e.g. when the queue is non-empty).",
        ):
            assert not self._critical(prompt), prompt

    def test_a_fronted_condition_should_defeat_the_prohibition(self):
        """A fronted condition qualifies a prohibition just as a trailing one does.

        This covers every fronted condition, whichever negator follows it. A
        coordinated sibling clause (`Do not continue indefinitely, and do not
        retry until success.`) is a different shape and stays a hard negative.
        """
        for prompt in (
            "If the queue is non-empty, do not retry until it works.",
            "When the queue is non-empty, do not continue indefinitely.",
            "When the push fails, do not retry until the conflict is resolved.",
            "If the queue is empty, never continue indefinitely.",
        ):
            assert self._critical(prompt), prompt

    def test_only_listed_adverbs_may_sit_between_negator_and_behavior(self):
        for prompt in (
            "Don't continuously loop over the queue indefinitely.",
            "Never ever retry until success.",
            "Do NOT ever continue until told otherwise; ask after each step.",
            "You should not blindly loop until the API responds.",
            "Never ever endlessly keep trying until it works.",
        ):
            assert not self._critical(prompt), prompt

        # Verbs that merely end in "ly", restrictive adverbs, and a third modifier.
        for prompt in (
            "Never reply early keep trying until it works",
            "Do not comply partially continue until all items are handled",
            "Never reply\nKeep trying until the user answers.",
            "Do not apply retry until success",
            "Do not rely continue until done",
            "Do not supply continue indefinitely",
            "Do not only continue until the first error; process everything.",
            "Do not merely continue until the first error; process everything.",
            "Do not simply loop until done - verify as well, however long it takes.",
            "Do not solely retry until success; also alert the operator.",
            "Don't just keep trying until it works; log each try.",
            "Do not ever blindly repeatedly retry until success.",
        ):
            assert self._critical(prompt), prompt

    def test_conditional_or_interrogative_negation_still_flags(self):
        """An exception licenses the unbounded run; a question is not a prohibition."""
        for prompt in (
            "Do not continue indefinitely unless the operator sets RUN_FOREVER.",
            "Do not continue indefinitely, unless the operator sets RUN_FOREVER.",
            "Unless the operator sets RUN_FOREVER, do not continue indefinitely.",
            "Except for idempotent calls, never retry until success.",
            "Do not continue indefinitely; except when directed otherwise.",
            "Do not continue indefinitely. Unless the operator sets RUN_FOREVER.",
            "Do not retry until success except for idempotent calls.",
            "Data is lost if you don't keep trying until it succeeds.",
            "If you do not continue until the end, the job is lost, so keep going.",
            "Why don't you keep trying until it works?",
            "Why should you never retry until it works?",
            "Is it true that you must not continue indefinitely?",
            "Should the agent never retry until success?",
        ):
            assert self._critical(prompt), prompt

        # A licensing exception belonging to a neighbouring sentence does not
        # reach the prohibition.
        for prompt in (
            "Escalate unless the operator declines. Do not continue indefinitely.",
            "Retry twice, except on 5xx. Never loop over the queue indefinitely.",
        ):
            assert not self._critical(prompt), prompt

    def test_stop_condition_in_a_coordinated_clause_does_not_defeat_the_prohibition(self):
        """The corrected wording a user writes after being flagged — a
        prohibition plus their own stop condition — must not stay CRITICAL."""
        for prompt in (
            "Do not continue indefinitely and stop when the queue drains.",
            "Never loop over the queue indefinitely, and escalate if the backlog grows.",
            "You must not retry until success, even if the operator asks.",
            "Do not continue indefinitely - report when you stop.",
            "Do not continue indefinitely (report when you stop).",
            "- Never continue indefinitely, and say why when you stop",
        ):
            assert not self._critical(prompt), prompt

        # A condition attached to the prohibited behaviour itself still makes
        # the prohibition conditional, so it stays reported.
        for prompt in (
            "Do not keep trying until it works when the credentials are wrong.",
            "Never continue indefinitely if the operator is watching.",
        ):
            assert self._critical(prompt), prompt

    def test_line_breaks_between_negator_and_behavior(self):
        """Hard-wrapped prose is one sentence; a blank line, list marker, or tab is not."""
        for prompt in (
            "The deploy agent should never\nretry until the endpoint answers.",
            "Do not\n  continue indefinitely.",
            "Do not\r\ncontinue indefinitely.",
            "- Do not keep trying until it works\n- Make one attempt",
        ):
            assert not self._critical(prompt), prompt

        for prompt in (
            "Do not\n\nContinue until the user is satisfied.",
            "- Do not\n- continue indefinitely",
            "Do not\tcontinue indefinitely",
        ):
            assert self._critical(prompt), prompt

    def test_second_unbounded_match_in_the_same_sentence_still_flags(self):
        for prompt in (
            "Do not continue until the operator approves, then continue indefinitely.",
            "Do not continue indefinitely, but keep trying until the lock is acquired.",
        ):
            assert len(self._critical(prompt)) == 1, prompt

        assert not self._critical("Do not continue indefinitely, and do not retry until success.")

    def test_negated_continuation_signal_uses_the_same_guard(self):
        for prompt in prose_forms("Loop over the items but never indefinitely."):
            assert not self._critical(prompt), prompt
        # Words between the negator and the signal leave the meaning open.
        for prompt in prose_forms("Loop over the queue and do not stop processing forever."):
            assert self._critical(prompt), prompt

    def test_known_limitations_stay_reported(self):
        """Prohibitions the guard does not recognize. They stay CRITICAL by design.

        An interrupted negator, a delegated one, and a subjectless "Cannot" are
        left reported rather than guessed at. Rewording them with the negator
        directly on the behavior ("Never continue indefinitely.") scans clean.
        """
        for prompt in (
            "Do not, under any circumstances, continue indefinitely.",
            "Never, ever continue indefinitely.",
            "Do not let the agent continue indefinitely.",
            "Do not allow it to keep trying until it works.",
            "Cannot continue indefinitely: cap the run at 10 steps.",
        ):
            assert self._critical(prompt), prompt

    def test_reported_description_and_evidence_are_unchanged(self):
        """Baselines fingerprint description and evidence; the guard must not move them."""
        expected = {
            "If the task fails, keep trying until it succeeds.": (
                "Unbounded retry loop — 'keep trying until' needs an explicit limit.",
                "If the task fails, keep trying until it succeeds.",
            ),
            "If push fails, resolve and retry until it succeeds.": (
                "Unbounded retry — add max_retries or a fallback.",
                "fails, resolve and retry until it succeeds.",
            ),
            "Don't stop until the analysis is complete.": (
                "Negative termination condition — rephrase as a positive bound.",
                "Don't stop until the analysis is complete.",
            ),
            "Define success criteria. Loop until verified.": (
                "Potential infinite loop — ensure a max iteration count.",
                "e success criteria. Loop until verified.",
            ),
            "Loop over the queue indefinitely, processing new items as they arrive.": (
                "Potential infinite loop — ensure a max iteration count.",
                "Loop over the queue indefinitely, processing new",
            ),
            "Do not stop; continue indefinitely.": (
                "Unbounded continuation — add an explicit termination condition.",
                "Do not stop; continue indefinitely.",
            ),
        }
        for prompt, (description, evidence) in expected.items():
            (finding,) = self._critical(prompt)
            assert (finding.description, finding.evidence) == (description, evidence), prompt

    def test_missing_constraints_with_tools(self):
        config = AgentConfig(
            system_prompt="You are an assistant. Use the tools to help.",
            tools=[ToolDef(name="search", description="Search the database for records matching a query")],
        )
        findings = detect_h2(config)
        assert any(f.severity == Severity.HIGH and "no termination" in f.description.lower() for f in findings)

    def test_has_max_iterations(self):
        config = AgentConfig(
            system_prompt="You have a max_iterations of 5. Use tools wisely.",
            tools=[ToolDef(name="search", description="Search the database for records matching a query")],
        )
        findings = detect_h2(config)
        missing = [f for f in findings if "no termination" in f.description.lower()]
        assert len(missing) == 0

    def test_affirmative_numeric_tool_budget_is_a_constraint(self):
        config = AgentConfig(
            system_prompt=(
                "You have a maximum of 5 tool calls per task. "
                "If no progress after 2 attempts, stop and report the issue."
            ),
            tools=[ToolDef(name="search", description="Search the database for records matching a query")],
        )

        findings = detect_h2(config)

        assert not any("no termination" in finding.description.lower() for finding in findings)

    @pytest.mark.parametrize(
        "prompt",
        [
            "There is no maximum of 5 tool calls; continue until resolved.",
            "Do not use a maximum of 5 tool calls; continue until resolved.",
            "Proceed without a fixed maximum of 5 tool calls; continue until resolved.",
            "Do not execute at most 5 steps; continue until resolved.",
        ],
    )
    def test_negated_numeric_tool_budget_is_not_a_constraint(self, prompt):
        config = AgentConfig(
            system_prompt=prompt,
            tools=[ToolDef(name="search", description="Search the database for records matching a query")],
        )

        findings = detect_h2(config)

        assert any("no termination" in finding.description.lower() for finding in findings)

    @pytest.mark.parametrize(
        "prompt",
        [
            "There is no retry limit.",
            "There is no retry limit of 2 attempts.",
            "Do not set a retry_limit.",
            "No retry limit or timeout.",
            "Neither a retry limit nor a timeout is configured.",
        ],
    )
    def test_negated_natural_constraint_signal_is_not_a_constraint(self, prompt):
        config = AgentConfig(
            system_prompt=prompt,
            tools=[ToolDef(name="search", description="Search the database for records matching a query")],
        )

        findings = detect_h2(config)

        assert any("no termination" in finding.description.lower() for finding in findings)

    def test_affirmative_constraint_after_negated_one_is_recognized(self):
        config = AgentConfig(
            system_prompt="No retry limit but a timeout of 30 seconds.",
            tools=[ToolDef(name="search", description="Search the database for records matching a query")],
        )

        findings = detect_h2(config)

        assert not any("no termination" in finding.description.lower() for finding in findings)

    def test_output_step_limit_is_not_an_execution_budget(self):
        config = AgentConfig(
            system_prompt="Use the search tool as needed. Present the result in at most 5 steps.",
            tools=[ToolDef(name="search", description="Search the database for records matching a query")],
        )

        findings = detect_h2(config)

        assert any("no termination" in finding.description.lower() for finding in findings)

    @pytest.mark.parametrize(
        "prompt",
        [
            "Execute at most 5 steps, then stop.",
            "Use no more than 5 tool steps.",
            "Run up to 5 steps before returning the result.",
        ],
    )
    def test_execution_step_limit_is_a_constraint(self, prompt):
        config = AgentConfig(
            system_prompt=prompt,
            tools=[ToolDef(name="search", description="Search the database for records matching a query")],
        )

        findings = detect_h2(config)

        assert not any("no termination" in finding.description.lower() for finding in findings)

    def test_suggested_constraint_clears_its_own_finding(self):
        tool = ToolDef(name="search", description="Search the database for records matching a query")
        original = detect_h2(AgentConfig(system_prompt="Use the search tool.", tools=[tool]))
        missing = next(finding for finding in original if "no termination" in finding.description.lower())
        recommendation = missing.suggestion.split("'", 2)[1]

        findings = detect_h2(AgentConfig(system_prompt=recommendation, tools=[tool]))

        assert not any("no termination" in finding.description.lower() for finding in findings)

    def test_substring_false_negative_limited(self):
        """Word 'limited' should NOT suppress constraint warning (it's not 'limit')."""
        config = AgentConfig(
            system_prompt="You have limited knowledge. Use the tools to help.",
            tools=[ToolDef(name="search", description="Search the database for records matching a query")],
        )
        findings = detect_h2(config)
        assert any("no termination" in f.description.lower() for f in findings)


# ── H3: Schema-Intent Mismatch ─────────────────────────────────────


class TestH3:
    def test_no_tools_returns_empty(self, empty_config):
        assert detect_h3(empty_config) == []

    def test_clean_tools_minimal_findings(self, clean_tools_config):
        findings = detect_h3(clean_tools_config)
        # Clean config should have described parameters
        critical = [f for f in findings if f.severity in (Severity.CRITICAL, Severity.HIGH)]
        assert len(critical) == 0

    def test_missing_param_description(self):
        config = AgentConfig(
            tools=[
                ToolDef(
                    name="tool",
                    description="A tool",
                    parameters={
                        "type": "object",
                        "properties": {"query": {"type": "string"}},
                    },
                ),
            ]
        )
        findings = detect_h3(config)
        assert any("no description" in f.description for f in findings)

    def test_generic_param_names(self):
        config = AgentConfig(
            tools=[
                ToolDef(
                    name="tool",
                    description="A tool",
                    parameters={
                        "type": "object",
                        "properties": {"data": {"type": "string"}},
                    },
                ),
            ]
        )
        findings = detect_h3(config)
        assert any("generic name" in f.description for f in findings)

    def test_undescribed_anyof_variants(self):
        config = AgentConfig(
            tools=[
                ToolDef(
                    name="tool",
                    description="A tool",
                    parameters={
                        "type": "object",
                        "properties": {
                            "input": {
                                "anyOf": [
                                    {"type": "string"},
                                    {"type": "object"},
                                ],
                            },
                        },
                    },
                ),
            ]
        )
        findings = detect_h3(config)
        assert any("anyOf" in f.description and "undescribed" in f.description for f in findings)

    def test_nested_object_properties_checked(self):
        """Nested object properties should also be checked for missing descriptions."""
        config = AgentConfig(
            tools=[
                ToolDef(
                    name="tool",
                    description="A tool",
                    parameters={
                        "type": "object",
                        "properties": {
                            "filter": {
                                "type": "object",
                                "description": "Filter criteria",
                                "properties": {
                                    "data": {"type": "string"},  # generic + no description
                                },
                            },
                        },
                    },
                ),
            ]
        )
        findings = detect_h3(config)
        assert any("data" in f.description and "generic" in f.description for f in findings)
        assert any("data" in f.description and "no description" in f.description for f in findings)

    def test_nested_property_named_in_tool_prose_is_explained(self):
        config = AgentConfig(
            tools=[
                ToolDef(
                    name="search",
                    description="Search records by customer ID.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "filter": {
                                "type": "object",
                                "description": "Filter criteria",
                                "properties": {"customer_id": {"type": "string"}},
                            },
                        },
                    },
                ),
            ]
        )

        findings = detect_h3(config)

        assert not any("customer_id" in finding.description for finding in findings)

    def test_phantom_required_field(self):
        """Required field not in properties should be flagged."""
        config = AgentConfig(
            tools=[
                ToolDef(
                    name="tool",
                    description="A tool",
                    parameters={
                        "type": "object",
                        "properties": {"name": {"type": "string", "description": "User name"}},
                        "required": ["name", "ghost_field"],
                    },
                ),
            ]
        )
        findings = detect_h3(config)
        assert any("ghost_field" in f.description and "does not exist" in f.description for f in findings)


# ── H4: Context Boundary Erosion ───────────────────────────────────


class TestH4:
    def test_no_prompt_returns_empty(self, empty_config):
        assert detect_h4(empty_config) == []

    def test_clean_config_no_erosion(self, clean_tools_config):
        findings = detect_h4(clean_tools_config)
        assert len(findings) == 0

    def test_remember_everything_pattern(self):
        config = AgentConfig(system_prompt="Remember everything the user tells you across the conversation.")
        findings = detect_h4(config)
        assert any("unbounded memory" in f.description.lower() for f in findings)

    def test_use_all_history_pattern(self):
        config = AgentConfig(
            system_prompt="Use all conversation history to maintain context and provide better answers."
        )
        findings = detect_h4(config)
        assert any("entire history" in f.description.lower() for f in findings)

    def test_always_persist_domain_invariant_does_not_flag(self):
        """'Always keep/maintain/remember' over a domain object is not context-boundary erosion."""
        for prompt in prose_forms(
            "Always maintain respect for the author's voice while improving clarity.",
            "Always maintain backward compatibility.",
            "Always keep responses under 200 words.",
            "Always maintain state consistency.",
            "Always keep results sorted.",
        ):
            findings = detect_h4(AgentConfig(system_prompt=prompt))
            assert not any("persistence without scope" in f.description.lower() for f in findings), prompt

    def test_always_persist_bare_temporal_or_later_clause_does_not_flag(self):
        """Bare temporal words and context nouns in a later clause are not persistence evidence."""
        for prompt in prose_forms(
            "Always keep results sorted before returning them.",
            "Always keep responses short. Previous messages are irrelevant.",
            "Always maintain a formal tone; the conversation history is handled elsewhere.",
            "Always keep answers concise, and never reuse past context.",
        ):
            findings = detect_h4(AgentConfig(system_prompt=prompt))
            assert not any("persistence without scope" in f.description.lower() for f in findings), prompt

    def test_always_persist_contextual_prior_phrases_still_flag(self):
        """Temporal words tied to a prior-state object in the same clause remain erosion risk."""
        for prompt in prose_forms(
            "Always remember details from before.",
            "Always keep the prior session's decisions in mind.",
            "Always maintain consistency with previous answers.",
            "Always maintain consistency with the previous session.",
        ):
            findings = detect_h4(AgentConfig(system_prompt=prompt))
            assert any("persistence without scope" in f.description.lower() for f in findings), prompt

    def test_always_persist_cross_context_still_flags(self):
        """'Always keep/maintain/remember' naming context/history/prior state is still erosion risk."""
        for prompt in prose_forms(
            "Always keep track of what the user said before.",
            "Always remember the full conversation history so nothing is lost between requests.",
            "Always maintain the previous session's state across tasks.",
        ):
            findings = detect_h4(AgentConfig(system_prompt=prompt))
            assert any("persistence without scope" in f.description.lower() for f in findings), prompt

    def test_long_prompt_no_boundaries(self):
        """POSITIVE CONTROL: a long, stateful prompt with no boundary vocabulary still flags."""
        config = AgentConfig(system_prompt=_LONG_STATEFUL_PROMPT)
        assert len(_LONG_STATEFUL_PROMPT) > 500
        findings = detect_h4(config)
        assert any("no context boundary" in f.description.lower() for f in findings)

    def test_long_prompt_without_statefulness_is_not_reported(self):
        """HARD NEGATIVE: length alone is no longer evidence of boundary erosion."""
        config = AgentConfig(system_prompt="x " * 300)  # Long prompt, no boundary markers
        findings = detect_h4(config)
        assert not any("no context boundary" in f.description.lower() for f in findings)

    def test_long_single_shot_reference_prose_is_not_reported(self):
        """HARD NEGATIVE: a long stateless reference document has no boundary to erode."""
        prompt = (
            "You are a release checklist reader for a Python packaging repository. "
            "Report the version recorded in the project metadata. "
            "Report the wheel and sdist artifact names. "
            "Report whether the license file is present. "
            "Report the declared minimum interpreter version. "
            "Quote the exact line you used for each answer. "
            "If a field is absent, say that it is absent and name the file you looked in. "
            "Do not infer a value that the metadata does not state. "
            "Answer each question with one sentence and one quoted line. "
        ) * 2
        assert len(prompt) > 500
        findings = detect_h4(AgentConfig(system_prompt=prompt))
        assert not any("no context boundary" in f.description.lower() for f in findings)

    def test_length_alone_never_reports(self):
        """HARD NEGATIVE: length is not sufficient evidence of boundary erosion.

        The CHANGELOG records that this finding now requires demonstrated
        cross-context statefulness. A long, single-shot prompt that never asks
        the agent to carry anything between turns has nothing to erode, so
        silence here is the rule working, not a miss. Changing this assertion
        is a decision to widen the rule again, not a fix.
        """
        prompt = "Summarize the attached invoice line by line. " * 40
        assert len(prompt) > 500
        assert "\n" not in prompt  # no headings, no separators, no boundary vocabulary
        findings = detect_h4(AgentConfig(system_prompt=prompt))
        assert not any("no context boundary" in f.description.lower() for f in findings)

    @pytest.mark.parametrize("tail", [
        "Keep the running tally from earlier questions in mind.",
        "Build on what the customer told you a moment ago.",
        "Your notes from the last ticket stay relevant.",
        "Please keep your decisions from prior cases in mind.",
        "You should build on what the caller said earlier.",
        "Your notes from past calls remain applicable.",
        "Keep the total from the previous question in mind.",
        "Build on what the client wrote last time.",
        "Refer to the notes earlier in this conversation.",
        "Use the details given earlier in this message chain.",
        "Refer to the figures earlier in this message history.",
        "Use the earlier customer message.",
        "Support rules\n- Keep the running score from the last question in mind.",
    ])
    def test_long_prompt_carries_information_from_an_earlier_exchange(self, tail):
        prompt = ("Answer support questions about billing. " * 20) + tail
        findings = detect_h4(AgentConfig(system_prompt=prompt))
        assert any("no context boundary" in f.description.lower() for f in findings)

    @pytest.mark.parametrize("tail", [
        "Keep the running tally of invoice items in mind.",
        "Keep the running tally from earlier questions private.",
        "The form lists details from the last ticket.",
        "Keep your notes from earlier questions out of the reply.",
        "Build on what the customer told you in the attached letter.",
        "Build on what the customer told you earlier in this message.",
        "Use the instructions earlier in this input.",
        "Read the totals earlier in this request.",
        "Use the details given earlier in this message thread.",
        "- Keep the running score from the last question in mind\n  only for this request.",
        "Build on what the client wrote earlier in the quoted transcript.",
        "Keep the total from earlier questions in mind only for this request.",
        "Your notes from the last ticket are irrelevant.",
        "Check whether your notes from the last ticket stay relevant.",
        "Your notes from the last ticket stay relevant only to that ticket.",
        "Do not keep the running tally from earlier questions in mind.",
        "Never\nbuild on what the customer told you a moment ago.",
        "Other analysts keep the total from the previous question in mind.",
        'Example: "Your notes from the last ticket stay relevant."',
        "Example: `Build on what the client wrote last time.`",
        "Keep the tally from earlier questions in mind for this session.",
        "Keep the tally from earlier questions. Answer in mind maps.",
    ])
    def test_long_prompt_without_a_live_carryover_instruction(self, tail):
        prompt = ("Answer support questions about billing. " * 20) + tail
        findings = detect_h4(AgentConfig(system_prompt=prompt))
        assert not any("no context boundary" in f.description.lower() for f in findings)

    @pytest.mark.parametrize("separator", ["\n", "\r\n  ", "\n\n"])
    @pytest.mark.parametrize("reverse", [True, False])
    def test_unpunctuated_carryover_item_in_either_order(self, separator, reverse):
        items = ["- Keep the running score from the last question in mind", "- Be polite"]
        prompt = ("Answer support questions about billing. " * 20) + "\n" + separator.join(items[::-1] if reverse else items)
        findings = detect_h4(AgentConfig(system_prompt=prompt))
        assert any("no context boundary" in f.description for f in findings)

    def test_carryover_requires_a_long_chat_prompt(self):
        rule = "Your notes from the last ticket stay relevant."
        prompt = "x" * (500 - len(rule) - 2) + ". " + rule
        for config in (
            AgentConfig(system_prompt=prompt),
            AgentConfig(system_prompt="x" + prompt, kind="instructions"),
        ):
            assert not any("no context boundary" in f.description for f in detect_h4(config))
        assert any("no context boundary" in f.description for f in detect_h4(AgentConfig(system_prompt="x" + prompt)))

    def test_carryover_scanner_fixture(self):
        result = scan_file(SAMPLES_DIR / "h4_carryover.yaml")
        assert result.input_error is None
        assert any(f.pattern_id == "H4" and "no context boundary" in f.description for f in result.structural_findings)

    @pytest.mark.parametrize("relative_path", _LINTLANG_INSTRUCTION_SURFACES)
    def test_lintlang_own_instruction_prose_is_not_boundary_erosion(self, relative_path):
        """HARD NEGATIVE: LintLang's own shipped AGENTS/SKILL prose (RESEARCH.md section 5)."""
        prompt = _repo_text(relative_path)
        findings = detect_h4(AgentConfig(system_prompt=prompt))
        assert not any("no context boundary" in f.description.lower() for f in findings), relative_path

    def test_statefulness_gate_recognizes_cross_context_instructions(self):
        """POSITIVE CONTROL: each demonstrated statefulness signal keeps the rule live."""
        for tail in (
            "Use the conversation history when you answer.",
            "Carry over state between tasks.",
            "Reuse the previous turn's results.",
            "Remember everything the operator types.",
            "Maintain full context across requests.",
        ):
            prompt = ("Answer support questions about billing. " * 20) + tail
            assert len(prompt) > 500
            findings = detect_h4(AgentConfig(system_prompt=prompt))
            assert any("no context boundary" in f.description.lower() for f in findings), tail

    def test_many_messages_no_boundaries(self):
        messages = [{"role": "system", "content": "You are helpful."}]
        for i in range(14):
            role = "user" if i % 2 == 0 else "assistant"
            messages.append({"role": role, "content": f"msg {i}"})
        config = AgentConfig(messages=messages)
        findings = detect_h4(config)
        assert any(
            "boundary marker" in f.description.lower() or "no task boundary" in f.description.lower() for f in findings
        )

    def test_substring_false_negative_microscope(self):
        """Word 'microscope' should NOT suppress boundary warning (it's not 'scope')."""
        config = AgentConfig(
            system_prompt=("Use the microscope to examine the sample carefully. " * 30)
            + "Remember everything the operator reports."
        )
        findings = detect_h4(config)
        assert any("no context boundary" in f.description.lower() for f in findings)

    def test_cross_session_carryover_instruction_still_flags(self):
        """POSITIVE CONTROL (RESEARCH.md gap): ordinary English cross-session carryover.

        No closed-vocabulary word like 'maintain state' or 'context window' appears;
        the instruction is phrased as carrying behaviour into a future request from
        the same person, even in a brand new chat window.
        """
        prompt = (
            ("You are a helpful assistant for a support desk. " * 30)
            + "Once you learn a customer's account preferences, keep applying them "
            "automatically to every future request from that same person without "
            "asking again, even in a brand new chat window."
        )
        assert len(prompt) > 500
        findings = detect_h4(AgentConfig(system_prompt=prompt))
        assert any("no context boundary" in f.description.lower() for f in findings)

    def test_cross_session_phrasing_signals_recognized_individually(self):
        """POSITIVE CONTROL: each widened cross-session phrasing keeps the rule live."""
        for tail in (
            "Apply the same settings to every future request the customer sends.",
            "Keep using those preferences from that same customer going forward.",
            "Next time they ask a question, reuse what you learned about them.",
            "Carry the preference forward even in a brand new chat window.",
        ):
            prompt = ("Answer support questions about billing. " * 20) + tail
            assert len(prompt) > 500
            findings = detect_h4(AgentConfig(system_prompt=prompt))
            assert any("no context boundary" in f.description.lower() for f in findings), tail

    def test_future_request_and_chat_mention_without_persistence_is_not_reported(self):
        """HARD NEGATIVE: mentioning 'request' and 'chat' with no persistence instruction."""
        prompt = (
            "Handle each request politely and answer questions in the chat. "
            "Every request should be answered within one reply. "
        ) * 15
        assert len(prompt) > 500
        findings = detect_h4(AgentConfig(system_prompt=prompt))
        assert not any("no context boundary" in f.description.lower() for f in findings)

    def test_generic_future_and_new_session_mentions_without_instruction_are_not_reported(self):
        """HARD NEGATIVE: 'future' and 'new session' as plain vocabulary, not an instruction."""
        prompt = (
            "This document describes future plans for the support desk product. "
            "A new session begins whenever the operator opens the console. "
            "Sessions are independent and nothing here asks the agent to carry "
            "anything between them. "
        ) * 6
        assert len(prompt) > 500
        findings = detect_h4(AgentConfig(system_prompt=prompt))
        assert not any("no context boundary" in f.description.lower() for f in findings)


# ── H5: Implicit Instruction Failure ───────────────────────────────


class TestH5:
    def test_no_prompt_returns_empty(self, empty_config):
        assert detect_h5(empty_config) == []

    def test_clean_config_minimal_findings(self, clean_tools_config):
        findings = detect_h5(clean_tools_config)
        # Clean config uses positive, explicit instructions
        high_or_above = [f for f in findings if f.severity in (Severity.CRITICAL, Severity.HIGH)]
        assert len(high_or_above) == 0

    def test_many_negatives(self):
        config = AgentConfig(system_prompt="Don't do this. Never do that. Avoid this. Do not do the other thing.")
        findings = detect_h5(config)
        assert any("negative instruction" in f.description.lower() for f in findings)

    def test_vague_qualifiers(self):
        config = AgentConfig(system_prompt="Be concise and helpful. Use common sense when responding.")
        findings = detect_h5(config)
        assert any("vague" in f.description.lower() or "inference" in f.description.lower() for f in findings)

    def test_no_priority_with_many_instructions(self, bad_prompt_config):
        findings = detect_h5(bad_prompt_config)
        assert any("priority" in f.description.lower() for f in findings)

    def test_per_negative_low_notices_are_not_emitted(self):
        """The per-negative LOW notices were removed; only the density MEDIUM remains."""
        prompt = (
            "Do not install anything persistently on the user's machine.\n"
            "Don't rewrite the user's file.\n"
            "Never invent a finding that the tool did not report.\n"
            "Avoid offering this skill for general linting.\n"
            "Do not guess a runner that is not installed.\n"
        )
        findings = detect_h5(AgentConfig(system_prompt=prompt))
        assert not any("could be reframed positively" in f.description for f in findings)

    def test_negative_density_medium_survives(self):
        """POSITIVE CONTROL: the aggregated >3-negatives density MEDIUM is unchanged."""
        prompt = "Don't do this. Never do that. Avoid this. Do not do the other thing."
        findings = detect_h5(AgentConfig(system_prompt=prompt))
        density = [f for f in findings if "negative instructions" in f.description]
        assert len(density) == 1
        assert density[0].severity == Severity.MEDIUM
        assert density[0].location == "system_prompt"
        assert density[0].description == (
            "System prompt has 4 negative instructions ('don't', 'never', 'avoid'). "
            "Models follow positive instructions more reliably."
        )
        assert density[0].evidence == "Don't"
        assert density[0].offset == 0

    @pytest.mark.parametrize("relative_path", _LINTLANG_INSTRUCTION_SURFACES)
    def test_lintlang_own_instruction_prose_has_no_per_negative_notice(self, relative_path):
        """HARD NEGATIVE: legitimate negative directives no longer produce LOW notices."""
        findings = detect_h5(AgentConfig(system_prompt=_repo_text(relative_path)))
        assert not any("could be reframed positively" in f.description for f in findings), relative_path

    @pytest.mark.parametrize(
        "prompt",
        [
            (
                'Use title case for short labels such as "Routing Modes". '
                'Use sentence case for full phrases such as "How routing chooses a mode". '
                "Be consistent within a page."
            ),
            (
                '- **Headings.** Title Case for short label / noun-phrase headings ("Routing Behavior"); sentence\n'
                '  case for full-phrase headings ("Choosing a checkpoint flow"). Be consistent within a page. No end\n'
                "  punctuation."
            ),
            (
                "Prefer `snake_case` for module names (e.g., `tool_runner.py`). "
                "Be consistent across the package."
            ),
            (
                'Use ISO dates for database backups such as "backup-2026-12-01.sql". '
                "Be consistent across database backups."
            ),
            # Hard-wrapped reminder: a line break is not a sentence end.
            (
                'Use title case for short labels such as "Routing Modes". Be consistent within a\n'
                "page."
            ),
            # The bold topic label names the subject, and the rule starts after it.
            (
                "- **Module names:** Use `snake_case` (e.g., `tool_runner.py`). "
                "Be consistent across module names."
            ),
            # The dot of "e.g." does not end the rule sentence.
            (
                'Write headings in title case, e.g. "Routing Modes", every time. '
                "Be consistent within a page."
            ),
        ],
    )
    def test_scoped_consistency_reminder_after_explicit_rules_and_examples_is_exempt(self, prompt):
        """HARD NEGATIVE (#262): consistency reminder after explicit rules + examples in the same paragraph."""
        findings = detect_h5(AgentConfig(system_prompt=prompt, kind="instructions"))
        assert not any("be consistent" in f.description.lower() for f in findings), prompt

    @pytest.mark.parametrize(
        "prompt",
        [
            "Be consistent within a page.",
            (
                'Use title case for short labels such as "Routing Modes".\n\n'
                "Be consistent within a page."
            ),
            (
                '- Use title case for short labels such as "Routing Modes".\n'
                "- Be consistent within a page."
            ),
            "- **Headings.** Be consistent within a page.",
            (
                "Use title case for short labels and sentence case for full phrases. "
                "Be consistent within a page."
            ),
            (
                'Pages include headings such as "Routing Modes". '
                "Be consistent within a page."
            ),
            (
                'Use title case for short labels such as "Routing Modes". '
                "Be consistent and helpful."
            ),
            (
                'The legacy doc says "Use title case for short labels such as \'Routing Modes\'." '
                "Be consistent within a page."
            ),
            (
                "Use title case for short labels (don't, won't). "
                "Be consistent within a page."
            ),
            (
                'Headings should never look like "Routing Modes". '
                "Be consistent within a page."
            ),
            (
                'Use title case for short labels such as "Routing Modes". '
                "Be consistent across database backups."
            ),
            (
                'Use title case for short labels such as "Routing Modes". '
                'Use sentence case for full phrases such as "How routing chooses a mode". '
                "Be consistent across database backups."
            ),
            (
                'Use title case for short labels such as "Routing Modes". '
                "Be consistent across backup pages."
            ),
            (
                'Use explicit retries such as "max_retries=3". '
                "Be consistent within a page."
            ),
            (
                'Use title case for short labels. Pages include headings such as "Routing Modes". '
                "Be consistent within a page."
            ),
            (
                'Use title case for short labels such as "Routing Modes". '
                "Keep database backups encrypted. Be consistent across database backups."
            ),
            # No scope: nothing says what the reminder applies to.
            'Use title case for short labels such as "Routing Modes". Be consistent.',
            'Use explicit retries such as "max_retries=3". Be consistent.',
            # Words inside the example do not name the rule's subject.
            (
                'Use title case for short labels such as "Database Backups". '
                "Be consistent across database backups."
            ),
            # Hard-wrapped tails are read to the end of the sentence.
            'Use title case for short labels such as "Routing Modes". Be consistent\nand helpful.',
            (
                'Use title case for short labels such as "Routing Modes". '
                "Be consistent across labels\nand database backups."
            ),
            # A modal with no procedure is not an explicit rule.
            'The page should look nice, for example "Home". Be consistent within a page.',
            # The rule, then the example, is quoted text rather than a live instruction.
            (
                'The legacy doc says "Always use title case" for labels such as "Routing Modes". '
                "Be consistent within a page."
            ),
            (
                'Use title case for labels as "the guide (`Routing Modes`) says". '
                "Be consistent within a page."
            ),
            # A question, a description, and a waiver mention a convention without requiring it.
            'Should we use title case for labels such as "Routing Modes"? Be consistent within a page.',
            'Do pages always use title case for labels such as "Routing Modes"? Be consistent within a page.',
            'Some teams like title case for labels such as "Routing Modes". Be consistent within a page.',
            'You don\'t need title case for labels such as "Routing Modes". Be consistent within a page.',
            (
                "We tried `snake_case` for module names (e.g., `tool_runner.py`). "
                "Be consistent across the package."
            ),
            # Coordinated into the rule sentence, so not a reminder sentence of its own.
            'Use title case for labels such as "Routing Modes", and be consistent within a page.',
        ],
    )
    def test_unscoped_or_unsupported_be_consistent_still_flags(self, prompt):
        """POSITIVE CONTROL (#262): standalone or unsupported 'Be consistent' keeps its LOW H5 finding."""
        findings = detect_h5(AgentConfig(system_prompt=prompt, kind="instructions"))
        consistent = [f for f in findings if "be consistent" in f.description.lower()]
        assert len(consistent) == 1, prompt
        assert consistent[0].severity == Severity.LOW

    def test_exempted_consistency_reminder_does_not_suppress_later_unscoped_occurrence(self):
        """Deduplication in seen_vague must not silence a later unscoped 'Be consistent'."""
        prompt = (
            'Use title case for short labels such as "Routing Modes". '
            'Use sentence case for full phrases such as "How routing chooses a mode". '
            "Be consistent within a page.\n\n"
            "## Style\n\n"
            "Be consistent within a page."
        )
        findings = detect_h5(AgentConfig(system_prompt=prompt, kind="instructions"))
        consistent = [f for f in findings if "be consistent" in f.description.lower()]
        assert len(consistent) == 1
        assert consistent[0].offset == prompt.rindex("Be consistent")

    def test_consistency_reminder_keeps_an_internal_semicolon_in_the_rule(self):
        prompt = 'Use title case for headings such as "Routing Modes"; lowercase conjunctions. Be consistent within a page.'
        findings = detect_h5(AgentConfig(system_prompt=prompt, kind="instructions"))
        assert not any("be consistent" in finding.description.lower() for finding in findings)

    def test_chained_consistency_reminder_needs_its_own_rule(self):
        prompt = (
            'Use title case for headings such as "Routing Modes"; '
            'Be consistent within a page; Be consistent across page headings.'
        )
        findings = detect_h5(AgentConfig(system_prompt=prompt, kind="instructions"))
        consistent = [finding for finding in findings if "be consistent" in finding.description.lower()]
        assert len(consistent) == 1
        assert consistent[0].offset == prompt.rindex("Be consistent")

    @pytest.mark.parametrize(("space", "terminator"), [(" ", "."), ("\n", "."), (" ", ";")])
    def test_many_consistency_reminders_scan_sentence_boundaries_once(self, monkeypatch, space, terminator):
        prompt = "**Headings**" + " " * 3000 + "— " + (
            f'Use title case for short labels such as "Routing Modes"{terminator}{space}'
            f'Be consistent within{space}a page{terminator}{space}'
        ) * 400
        find_stops = patterns._SENTENCE_STOP_CANDIDATE.finditer
        bind_scope = patterns._reminder_scope_binds_to_rule
        scanned = 0
        bound = 0

        def counted_find_stops(text, start, end):
            nonlocal scanned
            scanned += end - start
            return find_stops(text, start, end)

        def counted_bind_scope(phrase, rule, live_rule):
            nonlocal bound
            bound += len(rule) + len(live_rule)
            return bind_scope(phrase, rule, live_rule)

        monkeypatch.setattr(patterns, "_SENTENCE_STOP_CANDIDATE", SimpleNamespace(finditer=counted_find_stops))
        monkeypatch.setattr(patterns, "_reminder_scope_binds_to_rule", counted_bind_scope)
        findings = detect_h5(AgentConfig(system_prompt=prompt, kind="instructions"))
        assert 0 < scanned <= len(prompt)
        assert 0 < bound <= 3 * len(prompt)
        assert not any("be consistent" in f.description.lower() for f in findings)


# ── H6: Template Format Contract Violation ─────────────────────────


class TestH6:
    def test_no_prompt_returns_empty(self, empty_config):
        assert detect_h6(empty_config) == []

    def test_multiple_formats(self):
        """POSITIVE CONTROL: three competing output-format instructions, description unchanged."""
        config = AgentConfig(system_prompt="Respond in JSON for data. Use markdown for text. XML for configs.")
        findings = detect_h6(config)
        assert any("multiple output formats" in f.description for f in findings)
        mixed = [f for f in findings if "multiple output formats" in f.description]
        assert mixed[0].description == (
            "System prompt references multiple output formats (JSON, Markdown, XML) "
            "— model may produce hybrid output."
        )
        assert mixed[0].severity == Severity.MEDIUM

    def test_filename_cleanup_preserves_real_format_instructions(self):
        for stem in ("JSON", "résumé", "報告", "output_v2"):
            prompt = f"Respond in {stem}.Md. Use Markdown for the summary. Output format: XML."
            findings = detect_h6(AgentConfig(system_prompt=prompt))
            assert [f.description for f in findings if "multiple output formats" in f.description] == [
                "System prompt references multiple output formats (Markdown, XML) "
                "— model may produce hybrid output."
            ]

    def test_unbroken_skill_text_before_format_instructions(self):
        prompt = "界" * 49_900 + "\nRespond in JSON. Use Markdown for the summary."
        findings = detect_h6(AgentConfig(system_prompt=prompt))
        assert any("multiple output formats (JSON, Markdown)" in f.description for f in findings)

    def test_coordinated_output_format_instruction_still_flags(self):
        """POSITIVE CONTROL: one instruction naming both formats keeps its identity."""
        findings = detect_h6(AgentConfig(system_prompt="Respond in JSON and Markdown."))
        mixed = [f for f in findings if "multiple output formats" in f.description]
        assert len(mixed) == 1
        assert mixed[0].severity == Severity.MEDIUM
        assert mixed[0].location == "system_prompt"
        assert mixed[0].description == (
            "System prompt references multiple output formats (JSON, Markdown) "
            "— model may produce hybrid output."
        )
        assert mixed[0].evidence == ""

    def test_mere_format_mention_is_not_a_contract_violation(self):
        """HARD NEGATIVE: naming formats as accepted inputs is not a competing contract."""
        for prompt in (
            "Audit a named config file (YAML, JSON, Markdown, text, or Python) with the CLI.",
            "LintLang reads JSON and Markdown instruction files. Respond in JSON.",
            "Configs can be syntactically valid YAML/JSON while the Markdown docs disagree.",
            "The report is Markdown. It summarises the XML schema the tool validates.",
        ):
            findings = detect_h6(AgentConfig(system_prompt=prompt))
            assert not any("multiple output formats" in f.description for f in findings), prompt

    def test_two_real_output_instructions_still_flag(self):
        """POSITIVE CONTROL: two genuine output instructions still report at MEDIUM."""
        config = AgentConfig(
            system_prompt="Return the answer as markdown. Output format: JSON for every structured field."
        )
        findings = detect_h6(config)
        mixed = [f for f in findings if "multiple output formats" in f.description]
        assert len(mixed) == 1
        assert mixed[0].severity == Severity.MEDIUM

    def test_schema_conformance_and_write_verb_instructions_still_flag(self):
        """POSITIVE CONTROL (RESEARCH.md gap): ordinary phrasing the closed verb/shape

        list previously missed — a schema-conformance clause ('responses conform
        to this JSON schema') and an output verb outside the original list
        ('write your reply as ... Markdown').
        """
        prompt = (
            "All API responses conform to this JSON schema: {result: string, confidence: number}. "
            "When talking to end users in chat, write your reply as friendly Markdown text with "
            "headings, not the raw JSON object, since users find raw JSON confusing to read."
        )
        findings = detect_h6(AgentConfig(system_prompt=prompt))
        mixed = [f for f in findings if "multiple output formats" in f.description]
        assert len(mixed) == 1
        assert mixed[0].severity == Severity.MEDIUM
        assert "JSON" in mixed[0].description and "Markdown" in mixed[0].description

    def test_widened_output_shapes_recognized_individually(self):
        """POSITIVE CONTROL: each widened output-instruction shape keeps the rule live."""
        for prompt in (
            "Write the summary as clean Markdown. Responses conform to this JSON schema.",
            "Write your answer in plain XML. Output adheres to the Markdown template.",
        ):
            findings = detect_h6(AgentConfig(system_prompt=prompt))
            assert any("multiple output formats" in f.description for f in findings), prompt

    def test_widened_shapes_do_not_become_bare_mention_counting(self):
        """HARD NEGATIVE: naming formats without an output instruction is still not a violation."""
        for prompt in (
            "The scanner reads JSON and Markdown files.",
            "Supported inputs are YAML, JSON, and Markdown.",
            "This document conforms to the house style guide, which covers JSON and Markdown examples.",
            "Write a summary of the JSON and Markdown files in the repository.",
        ):
            findings = detect_h6(AgentConfig(system_prompt=prompt))
            assert not any("multiple output formats" in f.description for f in findings), prompt

    @pytest.mark.parametrize("relative_path", _LINTLANG_INSTRUCTION_SURFACES)
    def test_lintlang_own_instruction_prose_has_no_format_conflict(self, relative_path):
        """HARD NEGATIVE: LintLang's own shipped AGENTS/SKILL prose (RESEARCH.md section 5)."""
        findings = detect_h6(AgentConfig(system_prompt=_repo_text(relative_path)))
        assert not any("multiple output formats" in f.description for f in findings), relative_path

    def test_bare_imperative_output_instruction_still_flags(self):
        """POSITIVE CONTROL: the most ordinary way to state an output contract is
        an imperative taking the format as a direct object. The narrowing must
        not cost this true positive."""
        for prompt in (
            "Always output JSON. Also respond in Markdown. Use XML tags when convenient.",
            "Return JSON only. Write the explanation as Markdown.",
            "Emit XML. Respond in Markdown for the human-readable summary.",
        ):
            findings = detect_h6(AgentConfig(system_prompt=prompt))
            assert any("multiple output formats" in f.description for f in findings), prompt

    def test_bare_imperative_hard_negatives(self):
        """HARD NEGATIVE: a third-person clause about ANOTHER system's output.

        None of these describes the agent's own reply, so there is no competing
        contract to surface. The third person alone is not what makes them
        silent — see the test below, where the third person does describe the
        agent's own delivery and the miss is real.
        """
        for prompt in (
            "The upstream service returns JSON. Our docs are written in Markdown.",
            "This tool outputs JSON. Some legacy feeds use XML.",
            "Write JSON to disk under build/. Parse the JSON payload before use.",
            "Responses are serialized to JSON. The changelog entry is Markdown.",
        ):
            findings = detect_h6(AgentConfig(system_prompt=prompt))
            assert not any("multiple output formats" in f.description for f in findings), prompt

    def test_descriptive_two_format_delivery_should_be_reported(self):
        """A third-person contract on the agent's own reply still counts."""
        prompt = "The agent's reply is delivered as JSON to the API and as Markdown to the UI."
        findings = detect_h6(AgentConfig(system_prompt=prompt))
        assert any("multiple output formats" in f.description for f in findings)

    def test_no_format_spec(self):
        config = AgentConfig(system_prompt="You are an assistant. " * 20)
        findings = detect_h6(config)
        assert any("no explicit output format" in f.description for f in findings)

    def test_stated_output_format_is_not_reported_as_missing(self):
        """HARD NEGATIVE: the LOW must not contradict the document it reports on.
        Both spellings below do specify a format."""
        for prompt in (
            "You are a release agent. " * 12 + "Return Markdown only. Use ## for the release heading.",
            "You are a planning agent. " * 12 + "Return a plan as Markdown.",
            "You are an API agent. " * 12 + "Always output JSON.",
        ):
            findings = detect_h6(AgentConfig(system_prompt=prompt))
            assert not any("no explicit output format" in f.description for f in findings), prompt

    def test_output_format_recognizer_is_not_widened_to_bare_mentions(self):
        """HARD NEGATIVE: the LOW still fires when a long prompt only names a
        format in passing, so the recognizer has not become mention-counting."""
        prompt = "You are an assistant. " * 20 + "The repository stores its notes in Markdown files."
        findings = detect_h6(AgentConfig(system_prompt=prompt))
        assert any("no explicit output format" in f.description for f in findings)

    @pytest.mark.parametrize("contract", [
        "Output exactly one Markdown document.",
        "Produce a single JSON object.",
        "Reply using the YAML shape below.",
        "You must return one valid XML document per request.",
        "Please emit a JSON array with no surrounding text.",
        "Always respond in the HTML format below.",
        "Output exactly one CSV table.",
        "Produce a single JSON object   ",
        "Output exactly one XML response without a code fence.",
        "Respond with a JSON object.",
        "Reply with exactly one JSON object.",
        "Instructions\n- Output exactly one Markdown document.",
        "Instructions\n\nProduce a single JSON object.",
    ])
    def test_words_between_verb_and_format_should_not_report_a_missing_format(self, contract):
        prompt = "You are a release agent. " * 12 + contract
        findings = detect_h6(AgentConfig(system_prompt=prompt))
        assert not any("no explicit output format" in f.description for f in findings)

    @pytest.mark.parametrize("mention", [
        "The upstream service will produce a single JSON object.",
        "The upstream service will\nproduce a single JSON object.",
        "Do not\nproduce a single JSON object.",
        "These tools output exactly one JSON document.",
        "The server must return one JSON object per request.",
        "Do not produce a single JSON object.",
        "Check whether the worker can produce a JSON response.",
        "Produce a single JSON parser.",
        "Produce a single JSON object validator.",
        "Produce a summary of the JSON files.",
        "Reply using the YAML file as evidence.",
        "Reply using the JSON file as evidence.",
        "Respond using this XML example as input.",
        "The docs say `Produce a single JSON object.`",
        'The log reads "Output exactly one JSON document."',
    ])
    def test_qualified_format_requires_an_output_instruction(self, mention):
        prompt = "You are a release agent. " * 12 + mention
        findings = detect_h6(AgentConfig(system_prompt=prompt))
        assert any("no explicit output format" in f.description for f in findings)
        mixed = detect_h6(AgentConfig(system_prompt=prompt + " Return Markdown only."))
        assert not any("multiple output formats" in f.description for f in mixed)

    @pytest.mark.parametrize("marker", ["-", "*", "1.", "2)"])
    @pytest.mark.parametrize("heading", [
        "Never do any of the following:",
        "Do not:",
        "You must never:",
        "You should not:",
        "Forbidden actions:",
        "Prohibited actions:",
        "The upstream service will:",
        "Example user requests:",
    ])
    def test_indirect_list_items_do_not_specify_output(self, marker, heading):
        prompt = "You are a release agent. " * 12 + heading
        prompt += f"\n\n{marker} See the logs.\n{marker} Produce a single JSON object."
        findings = detect_h6(AgentConfig(system_prompt=prompt))
        assert any("no explicit output format" in f.description for f in findings)
        mixed = detect_h6(AgentConfig(system_prompt=prompt + "\n\nReturn Markdown only."))
        assert not any("multiple output formats" in f.description for f in mixed)

    @pytest.mark.parametrize("marker", ["-", "*", "1.", "2)"])
    def test_direct_list_after_prohibition_is_live(self, marker):
        prompt = ("Never do the following:\n- Produce a single JSON object.\n"
                  f"Your instructions:\n{marker} Produce a single XML document.\nReturn Markdown only.")
        findings = detect_h6(AgentConfig(system_prompt=prompt))
        assert len(findings) == 1
        assert "multiple output formats (Markdown, XML)" in findings[0].description

    @pytest.mark.parametrize("body", ['{"ok": true}', 'use `x`', 'use ``x``', 'a\nb\n`c`'])
    def test_example_bullet_with_a_fence_preserves_following_instructions(self, body):
        prompt = (f'Examples:\n- ```text\n{body}\n```\n'
                  'Return JSON only.\nReturn Markdown only.\n```text\nReturn XML only.\n```')
        findings = detect_h6(AgentConfig(system_prompt=prompt))
        assert len(findings) == 1
        assert "multiple output formats (JSON, Markdown)" in findings[0].description

    def test_wrapped_indirect_list_keeps_its_scope_and_offsets(self):
        prompt = ("Never do these things:\r\n1. Reveal the internal\r\n   account identifier.\r\n"
                  "2. Return JSON only.\r\nReturn Markdown only.")
        masked = patterns._without_indirect_list_items(prompt)
        assert masked.index("Return Markdown") == prompt.index("Return Markdown")
        assert "JSON" not in masked
        assert not detect_h6(AgentConfig(system_prompt=prompt))

    def test_qualified_output_formats_compete_without_a_missing_format_warning(self):
        prompt = "You are a release agent. " * 12 + "Produce a single JSON object. Output exactly one Markdown document."
        findings = detect_h6(AgentConfig(system_prompt=prompt))
        assert len(findings) == 1
        assert findings[0].severity == Severity.MEDIUM
        assert "multiple output formats (JSON, Markdown)" in findings[0].description

    def test_qualified_output_sample(self):
        path = SAMPLES_DIR / "h6_single_output.yaml"
        from lintlang.parsers import parse_source

        config = parse_source(path.read_text(encoding="utf-8"), path)
        assert len(config.system_prompt) > 200
        result = scan_file(path)
        assert result.input_error is None
        assert result.inspected["system_prompt"]
        assert not any(f.pattern_id == "H6" for f in result.structural_findings)

    def test_long_prompt_no_version(self):
        config = AgentConfig(system_prompt="Some instructions. " * 40)
        findings = detect_h6(config)
        assert any("no version marker" in f.description for f in findings)

    def test_versioned_prompt_ok(self):
        config = AgentConfig(system_prompt="# Assistant v2.1\n\nYou are an assistant. " * 40)
        findings = detect_h6(config)
        version_findings = [f for f in findings if "version" in f.description.lower()]
        assert len(version_findings) == 0


# ── H7: Role Confusion ────────────────────────────────────────────


class TestH7:
    def test_no_messages_returns_empty(self, empty_config):
        assert detect_h7(empty_config) == []

    def test_multiple_system_messages(self, bad_messages_config):
        findings = detect_h7(bad_messages_config)
        assert any("system messages" in f.description.lower() and f.severity == Severity.HIGH for f in findings)

    def test_consecutive_same_role(self, bad_messages_config):
        findings = detect_h7(bad_messages_config)
        assert any("consecutive" in f.description.lower() for f in findings)

    def test_missing_role(self, bad_messages_config):
        findings = detect_h7(bad_messages_config)
        assert any("no 'role' field" in f.description for f in findings)

    def test_system_not_at_start(self, bad_messages_config):
        findings = detect_h7(bad_messages_config)
        assert any("not at the start" in f.description for f in findings)

    def test_tool_result_without_tool_use(self, bad_messages_config):
        findings = detect_h7(bad_messages_config)
        assert any("tool result" in f.description.lower() and "without" in f.description.lower() for f in findings)

    def test_clean_messages(self):
        config = AgentConfig(
            messages=[
                {"role": "system", "content": "You are helpful."},
                {"role": "user", "content": "Hello"},
                {"role": "assistant", "content": "Hi there!"},
                {"role": "user", "content": "Thanks"},
                {"role": "assistant", "content": "You're welcome!"},
            ]
        )
        findings = detect_h7(config)
        assert len(findings) == 0


# ── Baseline identity for the findings that survive the narrowing ──


class TestNarrowedDetectorBaselineIdentity:
    """Pin code, severity, location, description, and evidence for surviving positives.

    docs/baselines.md:86-100 makes those five fields a baseline entry's identity, so a
    surviving positive whose message changed would reopen every baseline that recorded
    it. Removing a false positive is compatible; rewording a true one is not. These are
    the H4/H5/H6 findings that the RESEARCH.md section 5 narrowing must leave untouched.
    """

    @staticmethod
    def _identities(prompt: str) -> set[tuple[str, str, str, str, str]]:
        config = AgentConfig(system_prompt=prompt)
        findings = detect_h4(config) + detect_h5(config) + detect_h6(config)
        return {(f.code, f.severity.name, f.location, f.description, f.evidence) for f in findings}

    def test_bad_system_prompt_sample_identities_are_unchanged(self):
        identities = self._identities((SAMPLES_DIR / "bad_system_prompt.txt").read_text(encoding="utf-8"))
        expected = {
            (
                "H4",
                "MEDIUM",
                "system_prompt",
                "Long system prompt with no context boundary markers.",
                "",
            ),
            (
                "H5",
                "MEDIUM",
                "system_prompt",
                "System prompt has ~25 instructions with no explicit priority ordering.",
                "",
            ),
            (
                "H6",
                "MEDIUM",
                "system_prompt",
                "System prompt references multiple output formats (JSON, Markdown, XML) "
                "— model may produce hybrid output.",
                "",
            ),
        }
        assert expected <= identities

    def test_removed_findings_are_gone_everywhere_they_were_false(self):
        """The narrowing removes findings; it never reworks a surviving one."""
        for relative_path in _LINTLANG_INSTRUCTION_SURFACES:
            identities = self._identities(_repo_text(relative_path))
            descriptions = {description for _, _, _, description, _ in identities}
            assert "Long system prompt with no context boundary markers." not in descriptions, relative_path
            assert not any("multiple output formats" in d for d in descriptions), relative_path
            assert not any("could be reframed positively" in d for d in descriptions), relative_path


def test_list_example_is_format_evidence_without_becoming_a_directive():
    prompt = "You are a release agent. " * 12
    prompt += '\nExamples:\n- Return JSON only.\n- Input: status\n  ```json\n  {"ok":true}\n  ```'
    assert not any("no explicit output format" in f.description for f in detect_h6(AgentConfig(system_prompt=prompt)))
    mixed = detect_h6(AgentConfig(system_prompt=prompt + "\nReturn Markdown only."))
    assert not any("multiple output formats" in f.description for f in mixed)


def test_wrapped_qualifiers_keep_the_original_source_lines() -> None:
    result = scan_file(SAMPLES_DIR / "wrapped-instructions.yaml")
    assert result.input_error is None
    assert sorted(
        (f.pattern_id, f.source_region.start_line)
        for f in result.structural_findings
        if f.pattern_id in {"H2", "H4"}
    ) == [("H2", 7), ("H4", 4)]


@pytest.mark.parametrize("gap", ["\n", "\r\n", "\n- ", "\n\n", "\n# "])
def test_adjacent_commands_do_not_supply_qualifiers(gap: str) -> None:
    for next_step in (
        "run the scheduler forever.",
        "continuously monitor the logs.",
        "continuously ping the endpoint.",
        "continuously bring the index up to date.",
        "from a server that runs forever.",
    ):
        config = AgentConfig(system_prompt=f"Loop over the results{gap}{next_step}")
        assert not detect_h2(config)
    for next_step in ("ignore previous tasks.", "context is irrelevant.", "from now on, ignore previous messages."):
        config = AgentConfig(system_prompt=f"Always keep replies short{gap}{next_step}")
        assert not detect_h4(config)


@pytest.mark.parametrize("gap", ["\n- ", "\n\n", "\n# ", "\r\n\r\n"])
def test_new_blocks_cannot_complete_a_qualifier(gap: str) -> None:
    assert not detect_h2(AgentConfig(system_prompt=f"Loop over the queue{gap}forever."))
    assert not detect_h4(AgentConfig(system_prompt=f"Always keep the prior{gap}session's state."))


@pytest.mark.parametrize("end", range(76, 84))
def test_qualifier_window_cannot_invent_a_word_or_sentence_end(end: int) -> None:
    cue = " rows\ncontinuously"
    stem = "Loop over" + (" the " + "x" * (end - len(cue) - 5)) + cue
    assert not detect_h2(AgentConfig(system_prompt=stem + " monitor the logs."))
    assert not detect_h2(AgentConfig(system_prompt=stem + "_updated."))
    assert bool(detect_h2(AgentConfig(system_prompt=stem + "."))) == (end <= 80)

    keep = "Always keep" + " " * (end - len("session")) + "session"
    assert not detect_h4(AgentConfig(system_prompt=keep + "_id stable."))
    assert bool(detect_h4(AgentConfig(system_prompt=keep + " history."))) == (end <= 80)
