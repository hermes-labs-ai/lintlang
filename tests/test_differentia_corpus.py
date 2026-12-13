"""Precision tripwire for H1.6 against real, independently-authored descriptions.

Every other H1.6 test uses a pair someone chose to demonstrate a behaviour. That
is how the detector shipped false positives twice: the cases were selected to
match the design. This module measures it against text nobody wrote for us, and
freezes the result, so that a later lexicon edit cannot buy recall with silent
precision loss.

The corpus is kept out of this repository. To run these three opt-in checks,
extract the official marketplace snapshot at MARKETPLACE_REVISION and set
LINTLANG_DIFFERENTIA_CORPUS to the extracted root. The fixture verifies the
normalized descriptions before comparing the detector counts. Ordinary pytest
runs never inspect a user's installed marketplace. The Python 3.12 CI job runs these
checks separately against the pinned input.

Baseline measured 2026-08-05 by this module's own loader: 76 descriptions from
independent plugin authors, 2850 pairs.

    pair findings (H1.5 + H1.6)   5
    pairs within 1 term of firing 7
    pairs within 2 terms          14

Four of the five findings are an artifact of flattening: the Discord, iMessage
and Telegram plugins each ship a skill named `access` and `configure` with
descriptions identical but for the platform name. Within one plugin those never
meet; only this corpus puts them side by side. They are correct H1.5 reports of
near-duplicate text and wrong as a claim about any real manifest — one more
reason to read the pair count as 181 realistic pairs, not 2850.

The fifth is H1.5 on `agent-sdk-verifier-py` vs `-ts`, whose
descriptions are ~90% identical and differ only by the language name. H1.6
correctly stays quiet — the language IS the distinction — while H1.5 reports
that the surrounding text is near-duplicate. That is defensible, and it is
v0.3.2 behaviour: an earlier baseline of 0 was measured while a bug in the
H1.5 name guard was suppressing it.

Revised 2026-08-05 from 8/18 after making normalization lexicon-only, so that
number is no longer collapsed: `get_order` and `get_orders` are different
operations, and treating them as one spelling produced a "remove one" verdict
on `get_user`/`get_users`. Fewer terms now normalize together, so pairs sit
further from the boundary.

Previously revised from 10/23 after removing a length floor in the
informative-terms filter. That floor discarded tokens of two characters or
fewer, which made `v1`/`v2`, `get_po`/`get_so` and `top_10`/`top_100` read as
indistinguishable — false positives carrying a "remove one" recommendation.
Dropping it makes more tokens count as distinguishing, so pairs moved further
from the firing boundary. Verdicts did not change; sensitivity did. This
tripwire caught that, which is what it is for.

READ THE PAIR COUNT HONESTLY. Only 181 of those 2850 pairs are between tools
belonging to the *same* plugin, and only those can actually collide — plugin
skills are namespaced (`/plugin-a:scan` vs `/plugin-b:scan`), so two entries
from different authors never compete at decision time. Quoting 2850 overstates
the test by roughly 15x. The defensible statement is "no false positives across
181 realistic pairs", which is a modest result, not a strong one.

Two further limits worth stating before anyone cites this:

  - These are skill/agent descriptions, which are long and written to be
    matched. Real MCP tool descriptions run far shorter (median ~31 chars in a
    local sample) and are a systematically harder population that this corpus
    does not represent.
  - Hand-inspecting the 4 within-plugin near-misses, all 4 are correctly quiet:
    `agent-sdk-verifier-ts` vs `-py` differ only by language, which is a real
    distinction; `scan-researcher` vs `scan-inventory` are genuinely different
    roles. That is evidence the threshold sits in a sane place, on an easy
    population.

Zero unexpected findings is the important result: these are curated,
well-differentiated descriptions and a linter that fires on them is noise. The
near-miss counts are recorded alongside because they are what distinguishes
"correctly quiet" from "inert" — the nearest pair, `agent-sdk-verifier-py` vs
`agent-sdk-verifier-ts`, is separated by exactly one term ("python").

If a change moves these numbers, that is a real finding about the change. Decide
deliberately and update the constants with a note; do not adjust them to make a
red test green.
"""

from __future__ import annotations

import itertools
import json
import os
import re
from hashlib import sha256
from pathlib import Path

import pytest

from lintlang.patterns import AgentConfig, ToolDef, _differentia, detect_h1

# https://github.com/anthropics/claude-plugins-official/tree/ef76a72849764334ca1b4c4c4f76d29a184bf52c
MARKETPLACE_REVISION = "ef76a72849764334ca1b4c4c4f76d29a184bf52c"
CORPUS_ENV = "LINTLANG_DIFFERENTIA_CORPUS"
EXPECTED_CORPUS_SHA256 = "151b80d1f5e0b900c4618a224520e9eafa2962781be35b3a6ee10255809abad6"

# Was 5. The fifth was H1.5 on `agent-sdk-verifier-py` vs `-ts`, which the note
# above already calls a real distinction ("differ only by language"). H1.5 no
# longer reports differently-named tools whose descriptions each carry a term
# the other lacks (parallel families). The remaining 4 are same-name pairs.
EXPECTED_PAIR_FINDINGS = 4
EXPECTED_WITHIN_1 = 7
EXPECTED_WITHIN_2 = 14
EXPECTED_CORPUS_SIZE = 76

_FRONTMATTER = re.compile(r"^---\n(.*?)\n---", re.S)
_NAME = re.compile(r"^name:\s*(.+)$", re.M)
_DESCRIPTION = re.compile(r"^description:\s*(.+?)(?=\n[a-z_-]+:\s|\Z)", re.S | re.M)


def _load_corpus(marketplace: Path) -> list[tuple[str, str]]:
    """Real skill/agent/command descriptions from independent plugin authors."""
    seen: dict[str, str] = {}
    for path in sorted(marketplace.rglob("*.md"), key=Path.as_posix):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        matter = _FRONTMATTER.match(text)
        if not matter:
            continue
        block = matter.group(1)
        described = _DESCRIPTION.search(block)
        if not described:
            continue
        description = " ".join(described.group(1).split())
        if len(description) < 12:
            continue
        named = _NAME.search(block)
        name = named.group(1).strip() if named else path.parent.name
        # Key on owning plugin + name: two plugins may each ship a skill called
        # "commands", and both are legitimate independent entries.
        parts = path.relative_to(marketplace).parts
        plugin = parts[1] if len(parts) > 1 else parts[0]
        seen.setdefault(f"{plugin}\t{name}", description)
    return sorted(seen.items())


@pytest.fixture(scope="module")
def corpus() -> list[ToolDef]:
    directory = os.environ.get(CORPUS_ENV)
    if not directory:
        pytest.skip(f"set {CORPUS_ENV} to the official marketplace snapshot {MARKETPLACE_REVISION}")

    marketplace = Path(directory)
    if not marketplace.is_dir():
        pytest.fail(f"{CORPUS_ENV} must name the extracted marketplace directory")

    descriptions = _load_corpus(marketplace)
    encoded = json.dumps(descriptions, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    digest = sha256(encoded).hexdigest()
    assert digest == EXPECTED_CORPUS_SHA256, (
        f"expected marketplace snapshot {MARKETPLACE_REVISION} "
        f"(corpus SHA-256 {EXPECTED_CORPUS_SHA256}), got {digest}"
    )
    return [ToolDef(key.split("\t", 1)[1], desc) for key, desc in descriptions]


def test_no_false_positives_on_real_descriptions(corpus):
    """The precision half of the guarantee."""
    findings = [
        f
        for f in detect_h1(AgentConfig(tools=corpus))
        if f.code in ("H1.5", "H1.6")
    ]
    detail = "\n".join(f"  {f.code} {f.location}" for f in findings)
    assert len(findings) == EXPECTED_PAIR_FINDINGS, (
        f"expected {EXPECTED_PAIR_FINDINGS} pair findings across "
        f"{len(corpus) * (len(corpus) - 1) // 2} real pairs, got {len(findings)}:\n{detail}"
    )


def test_detector_is_quiet_not_inert(corpus):
    """The other half — zero findings must not be zero because nothing is measured.

    A detector that always returns "no" also scores zero false positives. What
    separates the two is whether real pairs land near the firing boundary.
    """
    within_1 = within_2 = 0
    for a, b in itertools.combinations(corpus, 2):
        only_a, only_b = _differentia(a, b)
        distance = min(len(only_a), len(only_b))
        within_1 += distance <= 1
        within_2 += distance <= 2

    assert within_1 == EXPECTED_WITHIN_1, (
        f"pairs within one term of firing moved: {within_1} (was {EXPECTED_WITHIN_1}). "
        "The detector's sensitivity changed even though its verdicts did not."
    )
    assert within_2 == EXPECTED_WITHIN_2, (
        f"pairs within two terms moved: {within_2} (was {EXPECTED_WITHIN_2})."
    )
    assert within_1 > 0, "no real pair is near the boundary — detector may be inert"


def test_corpus_is_actually_diverse(corpus):
    """Guard the guard: a corpus of near-duplicates would prove nothing."""
    assert len(corpus) == EXPECTED_CORPUS_SIZE
    assert len({t.description for t in corpus}) == len(corpus), "duplicate descriptions"
