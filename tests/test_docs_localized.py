"""Guardrails for localized quickstarts.

Localized quickstarts use commands from the English README and guide,
link back to the English README, and stay short.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
CANONICAL = REPO_ROOT / "README.md"
GUIDE = REPO_ROOT / "docs" / "guide.md"
LOCALES = ("zh-CN", "ru", "pt-BR")
MAX_LINES = 120

FENCE = re.compile(r"^```[^\n]*\n(.*?)^```", re.MULTILINE | re.DOTALL)
LINK = re.compile(r"\]\(([^)\s]+)\)")


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _blocks(text: str) -> list[str]:
    return [m.group(1).strip("\n") for m in FENCE.finditer(text)]


@pytest.fixture(params=LOCALES)
def quickstart(request: pytest.FixtureRequest) -> Path:
    return REPO_ROOT / "docs" / request.param / "README.md"


def test_quickstart_is_linked_from_canonical_readme(quickstart: Path) -> None:
    relative = quickstart.relative_to(REPO_ROOT).as_posix()
    assert any(
        target == relative or target.endswith(f"/blob/main/{relative}")
        for target in LINK.findall(_text(CANONICAL))
    )


def test_quickstart_code_blocks_are_verbatim_from_canonical_docs(quickstart: Path) -> None:
    canonical = _blocks(_text(CANONICAL)) + _blocks(_text(GUIDE))
    blocks = _blocks(_text(quickstart))
    assert blocks, "quickstart should contain at least one command block"
    for block in blocks:
        assert block in canonical, f"command block not in README.md or docs/guide.md:\n{block}"


def test_quickstart_version_literals_match_package_version(quickstart: Path, stable_version) -> None:
    text = _text(quickstart)
    literals = set(re.findall(r"(?<![\w.])\d+\.\d+\.\d+(?:rc\d+)?(?![\w.])", text))
    assert literals <= {stable_version}, literals


def test_quickstart_links_to_canonical_english_readme(quickstart: Path) -> None:
    authority = {
        "zh-CN": "权威",
        "ru": "Основная документация на английском",
        "pt-BR": "A documentação oficial é a versão em inglês",
    }
    text = _text(quickstart)
    assert "](../../README.md)" in text
    assert authority[quickstart.parent.name] in text


def test_quickstart_relative_links_resolve(quickstart: Path) -> None:
    for target in LINK.findall(_text(quickstart)):
        if re.match(r"[a-z][a-z0-9+.-]*:", target) or target.startswith("#"):
            continue
        path = (quickstart.parent / target.split("#", 1)[0]).resolve()
        assert path.exists(), f"broken relative link: {target}"


def test_quickstart_stays_short(quickstart: Path) -> None:
    lines = _text(quickstart).splitlines()
    assert len(lines) <= MAX_LINES, f"{len(lines)} lines; keep the page a landing doc"


def test_machine_guides_link_to_the_published_quickstarts() -> None:
    for name in ("llms.txt", "llms-full.txt"):
        urls = set(LINK.findall(_text(REPO_ROOT / name)))
        assert "https://lintlang.ai/docs/quickstart.md" in urls
        for locale in LOCALES:
            assert f"https://lintlang.ai/docs/{locale}/quickstart.md" in urls


def test_localized_guide_links_to_its_own_versioned_example(quickstart: Path) -> None:
    guide = _text(quickstart)
    url = f"https://lintlang.ai/docs/{quickstart.parent.name}/quickstart"
    assert url in LINK.findall(guide)
    for token in ("`ERROR`", "`SKIPPED`", "`--allow-uninspected`"):
        assert token in guide
